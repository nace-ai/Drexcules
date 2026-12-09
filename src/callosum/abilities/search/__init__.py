"""Code search: the project as a tree System 1 walks.

A request in the user's own words often shares no word with the code ("where do we decide a command is stuck"). Grep
and BM25 (`abilities/look/scout.py`) find what holds the request's words and nothing else, so System 2 started such
a request with no code, or the wrong code, in view. Here System 1 walks the project instead, as intern's
`decision_code` does. `locate/` is that engine, copied (see `locate/__init__.py`): the walk is the same.

    index   every file as a card and chunks, in a tree: folders first, then groups of files that import each other
            (`locate/index.py`, `tree.py`). Kept in `.callosum_code/index.json`. Built on its own, in a thread, when a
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

The whole tree is walked once a request. After that a look in words that names no folder or file gets the keyword
search, marked unsure, so System 2 may search for itself; one that names a folder or file walks that.

What a walk finds reaches System 2 as code, not as pointers, since it has no read of its own: the places in rank
order, as far as the look budget goes, and the rest named so that `look path:a-b` opens them (`opened`). System 1's
own search goes in as a note with the next cue, and into System 1's timeline; System 2's is its `look` call's result.

Where a walk runs is intern's (`Store.place`). A working directory in a git work tree is indexed whole, only the files
git sees. One that is not walked whole (a home folder, a folder of repositories, of documents, or one past MAX_FILES)
is searched a scope at a time: the scope in the git work tree that holds it, else on its own, from that tree's own
index, built at its first search; an index already built between the scope and that root is used. Intern's agent
gives the scope; here System 2 gives it in a look, and for System 1's own search it is found by rule (`aim`).

The walk replaced the search by the request's words as the way code is found (18 Nov 2026): no keyword search reads
the project before System 1's first move any more. That search (`abilities/look/scout.py`) is the first tier of
System 1's own search (`_near`): a walk costs 60 to 150 asks whatever the question, and where System 1 is sure of a
part the request's words found, that part is shown and no walk runs. Nor does one run where the request names code
the project holds (a name, a path, a traceback's frame): the agent is told the search was not sure and greps for it
itself, as a plain loop does. A walk is for requests in words that name nothing in the code. It is also what runs where no walk can: a
folder of documents, a working directory not walked whole when the request names nothing in it, a walk System 1
did not answer in time, or code search turned off. A walk that cannot run is never an error of the session.
"""

from __future__ import annotations

import asyncio
import re
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import names, prompts
from callosum.abilities import Ability
from callosum.abilities.look import engine
from callosum.abilities.look.scout import scout
from callosum.abilities.search.client import DecisionClient
from callosum.abilities.search.locate.index import DOCUMENT_SUFFIXES, TooManyFiles, default_processors, sample
from callosum.abilities.search.locate.search import GAP, MIN_PROB, Questions, SearchResult, search, survivors
from callosum.abilities.search.locate.store import PLACES_SHOWN, Store, _walked
from callosum.abilities.search.locate.trace import SearchTrace
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall
from callosum.tools import Job
from callosum.workspace.job import named_folders, too_broad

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
    """Whether ``path`` is a document, or a folder whose files (`sample`) are more documents than code and text; an
    image counts as neither. Such a folder is the documents ability's."""
    if path.is_file():
        return path.suffix.lower() in DOCUMENT_SUFFIXES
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


def opened(
    root: Path, index: Index, result: SearchResult, budget: int, asks: int = 0, prefix: str = ""
) -> engine.Looked:
    """A walk's result as what System 2 is shown. The places the result's survivor rule keeps (intern's tool shows
    the same ones), in rank order: each opened as its lines are now while the budget lasts, the rest named. A place
    inside one already opened, or holding it (a method and its class), is not opened twice. Where the first place
    alone is past the budget (a long class), its first lines are shown. `prefix`: where the walk's tree lies from
    the working directory ("" when it is the working directory), put before each path."""
    kept = survivors([(str(n), p.score) for n, p in enumerate(result.places) if p.score > 0], GAP, PLACES_SHOWN)
    out, used = engine.Looked(), 0
    for place in [result.places[int(n)] for n, _ in kept]:
        if place.key is None or place.unit != "line":  # a file the index cut into no parts: its first lines
            part = engine.place(root, place.path, 1, None)
        else:
            part = engine.place(root, place.path, place.start, place.end)
        if part is None:
            continue
        part.path = prefix + part.path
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
        # Why no walk can run over the whole working directory ("" when one can): a home folder, a folder of
        # repositories or of documents is never indexed whole, and a scope under it is searched in its own tree.
        self.home = "the session has not opened yet"
        self.repos: list[str] = []  # the repositories right under a working directory that is not one
        # What System 1's own search walks where the working directory cannot be walked whole: the folder a request
        # names, the repository it names, or the only one there. A follow-up that names none keeps it.
        self.target: Path | None = None
        self.building: asyncio.Task | None = None  # the index's first build, in a git work tree
        self.git = False  # the working directory is in a git work tree: what a walk indexes whole
        self.searched = False  # System 1 has searched for the request in progress
        self.own: set[str] = set()  # the ids of System 1's own search calls
        self.shown = False  # its latest one found code the thread did not show
        self.unsure = False  # and System 1 was not sure of it, or it found none
        self.resting = 0.0  # until when no walk is tried, after one System 1 did not answer
        self.client: DecisionClient | None = None  # one a session: its cache answers an ask it has answered before
        # The trees walked whole (no scope named) for the request in progress, as (root, scope): once a request. On
        # SWE-bench with DeepSeek (2 Dec 2026), System 2's looks walking the whole project again were 30% of what
        # walks cost, 57 walks in 52 runs.
        self.wide: set[tuple[Path, str | None]] = set()

    def new_request(self) -> None:
        self.searched = False
        self.wide.clear()

    # ------------------------------------------------------------------ the index
    async def open(self) -> None:
        """When the session opens: whether the working directory is a folder a walk can search whole, and in a git
        work tree the index is built now, in the background (seconds for a project; a model is never called)."""
        if not self.settings.search:
            self.home = "code search is turned off"
            return
        cwd = self.cwd.resolve()
        self.home, self.git, self.repos = await asyncio.to_thread(self._fit, cwd)
        if self.home:
            self.store.apart.add(cwd)  # intern's: a scope under it is searched in its own tree (`Store.place`)
        self._index()

    def _index(self) -> None:
        """The index a walk reads, built in the background where walks are on: the keyword search needs none."""
        if self.settings.walk and self.git and not self.home and self.building is None:
            self.building = self.rt.spawn(self._build(self.cwd.resolve()))

    def set_walk(self, on: bool) -> None:
        """The walk switched on or off mid-session (`/s1_caps`): on, its index is built now."""
        self.settings.walk = on
        if on:
            self._index()

    async def aim(self, text: str) -> None:
        """Before a request, or the user's answer to a question, where the working directory cannot be walked whole:
        what System 1's own search walks. As intern's agent would give `decision_code` its scope, but by rule: a folder
        the request names (`nace/intern/`, `~/notes`, an absolute path), else a repository right here it names by
        name ("in intern"), else the only one here; each searched in its own git work tree, or on its own outside git
        (`Store.place`). Its index is built now, in the background. Naming none, the last one stays: a follow-up seldom
        names it again. (18 Nov 2026: asked from the home folder how code in nace/intern/ works, System 1 had no
        search to choose, and the keyword search read the whole home folder.)"""
        if not self.settings.search or not self.home:
            return
        cwd = self.cwd.resolve()
        folders = [f for f in await asyncio.to_thread(named_folders, text, cwd) if f != cwd]
        words = set(re.findall(r"[\w.-]+", text.lower()))
        folders += [cwd / r for r in self.repos if r.lower() in words]
        if not folders and len(self.repos) == 1:
            folders = [cwd / self.repos[0]]
        for folder in folders:
            if (where := await asyncio.to_thread(self._where, str(folder))) is not None:
                self.target = folder
                if self.settings.walk:
                    self.building = self.rt.spawn(self._build(where[0]))
                return
        if folders:  # it names only folders no walk can search (documents): none for this request
            self.target = None

    def _where(self, scope: str | None) -> tuple[Path, str | None] | None:
        """The tree a walk runs in and the scope there, by intern's `Store.place`: `scope` (from the working directory,
        or absolute; System 1's target when none) in the working directory's index where that can be walked whole,
        else in the git work tree that holds it, else on its own; an index already built between the scope and that
        root is used. None where no walk can run: a folder of documents, one too broad, nothing to search."""
        scope = scope or (str(self.target) if self.target is not None else None)
        cwd = self.cwd.resolve()
        if not scope:
            return None if self.home else (cwd, None)
        try:
            elsewhere, within = self.store.place(scope, cwd)
        except FileNotFoundError:
            return None
        root = elsewhere or cwd
        target = root / within if within else root
        if (root == cwd and self.home) or too_broad(root) or mostly_documents(target):
            return None
        return root, within

    def walks(self, folder: Path) -> bool:
        """A walk can be tried now for a request about `folder`: the working directory where it is walked whole, or
        System 1's target is there."""
        folder, cwd = folder.resolve(), self.cwd.resolve()
        if not self.available:
            return False
        if self.target is None:
            return not self.home and folder.is_relative_to(cwd)
        return folder == cwd or folder.is_relative_to(self.target)

    def prefix(self, root: Path) -> str:
        """What goes before a path of the tree at `root` for it to name the file from the working directory."""
        cwd = self.cwd.resolve()
        if root == cwd:
            return ""
        return f"{root.relative_to(cwd).as_posix()}/" if root.is_relative_to(cwd) else f"{root}/"

    def _fit(self, cwd: Path) -> tuple[str, bool, list[str]]:
        """Why `cwd` cannot be walked whole ("" when it can), whether it is in a git work tree, and the repositories
        right under it when it is not one."""
        if mostly_documents(cwd):
            return "the working directory holds mostly documents, which the code index does not read", False, []
        if in_git_work_tree(cwd):
            return "", True, []
        repos = repositories(cwd)
        if too_broad(cwd):
            return "the working directory is a home folder, or holds one: not indexed as a whole", False, repos
        if repos:
            # Only what git sees is indexed, so a folder of repositories is not: a plain walk would index what each
            # one's .gitignore keeps out. Each is searched on its own, from its own index (intern's `apart`).
            shown = ", ".join(repos[:LISTED]) + (f" and {len(repos) - LISTED} more" if len(repos) > LISTED else "")
            return f"the working directory is not a git repository; it holds {shown}", False, repos
        return "", False, []

    async def _build(self, root: Path) -> None:
        try:
            await self.store.ready(self.cwd, root)
        except Exception as e:  # too many files, a folder that cannot be read: no walk here, and the session goes on
            why = f"the code index could not be built ({type(e).__name__}: {e})"[:300]
            if root == self.cwd.resolve():  # past MAX_FILES it is in `store.too_many`: a scope is searched on its own
                self.home = why
            self.emit({"type": "indexing", "name": self.store.name, "root": str(root), "error": why})

    @property
    def why(self) -> str:
        """Why System 1's own search cannot run for the request ("" when it can)."""
        return "" if self.target is not None else self.home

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
    async def looked(self, line: str, scope: str | None, budget: int) -> engine.Looked | None:
        """A line of words in System 2's `look`: searched as System 1's own search is."""
        return await self.find(line, scope, budget, near=True, asked=True)

    async def find(
        self,
        question: str,
        scope: str | None = None,
        budget: int | None = None,
        near: bool = False,
        asked: bool = False,
    ) -> engine.Looked | None:
        """What a search in words finds for `question`, opened. `near`: the cheap search goes first (`_near`). Where
        System 1 is sure of what that found, it is the result. Where it is not, the result says so (`unsure`) and
        the agent may search for itself; with walks on (`settings.walk`) the walk runs instead, and what it finds
        is the result (`opened`). Not where the question names code the project holds (`Scouted.named`): the
        agent finds that with a grep of its own, for less than a walk costs (SWE-bench with Sonnet, build 59, 9 Dec
        2026: a walk was a median 181 asks, 22 s and $0.018, and took $0.0017 off System 2's bill). `asked`: the question is System 2's, in a look. None when nothing here can
        search, or a walk did not finish: the caller searches by keywords."""
        if time.monotonic() < self.resting or not question.strip():
            return None
        named = scope is not None
        if (where := await asyncio.to_thread(self._where, scope)) is None:
            return None
        root, scope = where
        again = not named and (root, scope) in self.wide  # the whole tree has been walked for this request
        usage, started = self.s1.usage, time.monotonic()
        asks, cost = usage.asks, usage.cost_usd
        event = {"type": "search", "question": question[:300], "scope": scope}
        if root != self.cwd.resolve():
            event["root"] = str(root)
        budget = budget or self.settings.look_budget
        out, sure, named = await self._near(root, scope, question, budget, asked) if near else (None, False, [])
        if out is not None and (sure or not self.settings.walk or again or named):
            out.unsure = not sure
            out.judged, out.seconds = usage.asks - asks, time.monotonic() - started
            self.emit(
                {
                    **event,
                    "tier": "keywords",
                    "sure": sure,
                    "seconds": round(out.seconds, 2),
                    "asks": out.judged,
                    "cost_usd": round(usage.cost_usd - cost, 6),
                    "shown": out.shown(),
                    "also": len(out.also),
                    **({"walked": "the whole tree, earlier in this request"} if again and not sure else {}),
                    **({"named": named[:8]} if named and not sure else {}),
                }
            )
            return out
        if not self.settings.walk or again:
            return None

        async def walk() -> tuple[Index, SearchResult]:
            index = await self.store.ready(self.cwd, root)  # built at its first search, refreshed when files changed
            self.client = self.client or DecisionClient(self.s1.backend, usage=usage)
            return index, await search(
                index, root, question, self.client, CODE, scope=scope, trace=self.traced, lexical=True
            )

        try:
            index, result = await asyncio.wait_for(walk(), self.settings.search_timeout_s)
        except TooManyFiles as e:  # as intern's: a tree past MAX_FILES is not walked; a narrower scope can be
            self.emit({**event, "error": str(e)[:300]})
            return None
        except Exception as e:  # System 1 down or slow, an index that cannot be built: the session goes on without
            self.resting = time.monotonic() + REST_S
            seconds = round(time.monotonic() - started, 2)
            self.emit({**event, "seconds": seconds, "error": f"{type(e).__name__}: {e}"[:300]})
            return None
        if not named:
            self.wide.add((root, scope))
        out = await asyncio.to_thread(opened, root, index, result, budget, usage.asks - asks, self.prefix(root))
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

    async def _near(
        self, root: Path, scope: str | None, question: str, budget: int, asked: bool = False
    ) -> tuple[engine.Looked | None, bool, list[str]]:
        """The cheap search: the question's words by keywords and BM25 (`look/scout.py`), System 1 judging the 24
        best parts in two asks, about a second. What it found, whether System 1 is sure of its best part
        (`settings.search_sure`), and the code the question names that the project holds (`Scouted.named`). None
        where it could not run (System 1 down or slow; the first tier turned off).

        For a look of System 2's (`asked`) the best part is the best one the thread does not show yet: an agent
        that asks again in words has read what the words find. With walks on, a scope that is one file is the
        walk's, which reads the file's parts; without, the file's name is one of the words searched for."""
        where = root / scope if scope else root
        if not where.is_dir():
            if self.settings.walk:
                return None, False, []
            where, scope = root, None
        if self.settings.search_sure > 1:
            return None, False, []
        ask = {"question": engine.ASKED, "lead": "The agent asks to see"} if asked else {}
        try:
            found = await asyncio.wait_for(
                scout(where, question, self.s1, budget, **ask), self.settings.scout_timeout_s
            )
        except Exception:  # System 1 down or slow: the caller has its own way out
            return None, False, []
        if found.s1_failed:
            return None, False, []
        prefix = self.prefix(root) + (f"{scope}/" if scope else "")
        best = found.chunks
        if asked:
            best = [c for c in best if not self.rt.look.seen.covers(prefix + c.path, c.start, c.end)]
        out = engine.Looked()
        out.parts = [engine.Part(prefix + c.path, c.start, c.end, c.name, c.text, c.p) for c in found.chunks]
        out.also = [f"{prefix}{c.path}:{c.start}-{c.end} {c.name}" for c in found.also]
        return out, bool(best) and best[0].score >= self.settings.search_sure, found.named

    async def run(self) -> None:
        """System 1's own step, the `search` move: a search for the request (`asked`). It runs as System 2's calls do (a job the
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
        """The body of System 1's own search call: the cheap search, then the walk where that was not sure, without
        what the thread already shows. Finding nothing is a result, not a failure: System 1 reads it and decides
        what comes next."""
        self.shown = False
        seen = self.rt.look.seen
        found = await self.find(question, near=True)
        if found is None:
            # the walk did not finish: what the request names and its words find, as a look by keywords would
            found = await engine.look(self.cwd, question, self.s1, seen, self.settings.look_budget)
        else:
            found.parts = [p for p in found.parts if not seen.covers(p.path, p.start, p.end)]
            for part in found.parts:
                seen.add(part.path, part.start, part.end)
        self.rt.look.report("s1", f"search: {question}", found)
        self.shown = bool(found.parts)
        self.unsure = found.unsure or not self.shown
        if self.shown:
            self.rt.look.oriented = True
        if self.unsure:
            self.rt.look.free_up("System 1's search was not sure of what it found")
        return found.text() or "The search found only code the agent has already been shown."

    def note(self, job: Job) -> str | None:
        """What System 2 is told of System 1's own search: the code it found, and where System 1 was not sure of it
        or found none, that the agent's own search commands run."""
        r = job.result
        if not job.attached or r is None or job.status != "done":
            return None
        if not self.shown:
            return prompts.SEARCHED_NOTHING_NOTE
        return (prompts.SEARCHED_UNSURE_NOTE if self.unsure else prompts.SEARCHED_NOTE).format(code=r.content)
