"""System 1 owns project search, including follow-up requests for evidence.

The default path ranks bounded local candidates and shares the chosen code with both
systems. Plain-language location questions can go straight from outlines to a symbol.
Searches share a per-request decision allowance. Exact reads and lexical ranking always
remain available. --walk opts into the costlier indexed tree search for weak matches.
Each tree is then walked whole at most once per request. A scoped question can still
search a narrower subtree. Files are opened from disk and checked against the thread
before the next generation.
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

from drexcules import names, prompts
from drexcules.abilities import Ability
from drexcules.abilities.look import engine
from drexcules.abilities.look.outline import Allowance
from drexcules.abilities.look.scout import scout
from drexcules.abilities.search.client import DecisionClient
from drexcules.abilities.search.folder import modules
from drexcules.abilities.search.locate.index import DOCUMENT_SUFFIXES, TooManyFiles, default_processors, sample
from drexcules.abilities.search.locate.search import GAP, MIN_PROB, Questions, SearchResult, search, survivors
from drexcules.abilities.search.locate.store import PLACES_SHOWN, Store, _walked
from drexcules.abilities.search.locate.trace import SearchTrace
from drexcules.environment import git_executable, process_env
from drexcules.ids import new_id
from drexcules.llm.messages import AssistantMessage, ToolCall
from drexcules.tools import Job
from drexcules.workspace.job import named_folders, too_broad

if TYPE_CHECKING:
    from drexcules.abilities.search.locate.index import Index
    from drexcules.runtime import Runtime


def walk_issue() -> str:
    """A default install has every dependency for bounded search and exact lookups."""
    if all(importlib.util.find_spec(name) is not None for name in ("networkx", "numpy", "scipy")):
        return ""
    return "Tree walks require the optional drexcules[walk] extra. Install with '.[walk]' from the checkout or omit --walk for bounded search."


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
        done = subprocess.run(
            [git_executable(), "rev-parse", "--is-inside-work-tree"],
            env=process_env(),
            cwd=path,
            capture_output=True,
            timeout=30,
        )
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
    out = engine.Looked()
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
        out.parts.append(part)
    out.fit(budget)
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

        self.shown = False  # its latest one found code the thread did not show
        self.unsure = False  # and System 1 was not sure of it, or it found none
        self.resting = 0.0  # until when no walk is tried, after one System 1 did not answer
        self.client: DecisionClient | None = None  # one a session: its cache answers an ask it has answered before
        # The trees walked whole (no scope named) for the request in progress, as (root, scope): once a request. On
        # SWE-bench with DeepSeek (2 Dec 2026), System 2's looks walking the whole project again were 30% of what
        # walks cost, 57 walks in 52 runs.
        self.wide: set[tuple[Path, str | None]] = set()
        self.allowance = Allowance()

    def new_request(self) -> None:
        self.searched = False
        self.wide.clear()
        self.allowance = Allowance()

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

    def set_walk(self, on: bool) -> str:
        """Switch the walk mid-session. Explain an unavailable capability without changing the setting."""
        if self.settings.inspect:
            return "Tree walks are disabled in inspection mode."
        if on and (issue := walk_issue()):
            return issue
        self.settings.walk = on
        if on:
            self._index()
        return ""

    async def aim(self, text: str) -> None:
        """Before a request, or the user's answer to a question, where the working directory cannot be walked whole:
        what System 1's own search walks. As intern's agent would give `decision_code` its scope, but by rule: a folder
        the request names (`work/shop/`, `~/notes`, an absolute path), else a repository right here it names by
        name ("in shop"), else the only one here; each searched in its own git work tree, or on its own outside git
        (`Store.place`). Its index is built now, in the background. Naming none, the last one stays: a follow-up seldom
        names it again. (18 Nov 2026: asked from the home folder how code in a subfolder works, System 1 had no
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
        """Can the controller choose a search in this folder, even with the tree walk disabled?"""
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
        the agent can request more specific evidence. With walks on (`settings.walk`) the walk runs, and what it finds
        is the result (`opened`). `asked`: the question is System 2's, in a look. None when nothing here can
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
        out, sure = await self._near(root, scope, question, budget, asked) if near else (None, False)
        if out is not None and (sure or not self.settings.walk or again):
            out.unsure = not sure
            out.judged, out.seconds = usage.asks - asks, time.monotonic() - started
            self.emit(
                {
                    **event,
                    "tier": "folder" if out.method == "folder" else "keywords",
                    "method": out.method,
                    "batches_left": self.allowance.remaining,
                    "sure": sure,
                    "seconds": round(out.seconds, 2),
                    "asks": out.judged,
                    "cost_usd": round(usage.cost_usd - cost, 6),
                    "shown": out.shown(),
                    "also": len(out.also),
                    **({"walked": "the whole tree, earlier in this request"} if again and not sure else {}),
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
    ) -> tuple[engine.Looked | None, bool]:
        """Compare just the scoped candidates. For a follow-up, judge certainty by fresh evidence."""
        where = root / scope if scope else root
        within = None
        if not where.is_dir():
            if self.settings.walk:
                return None, False
            within, where, scope = scope, root, None
        if self.settings.search_sure > 1:
            return None, False
        if not asked and not scope and not within and not self.settings.walk and not self.home:
            folder = await asyncio.to_thread(modules, root, question, self.rt.look.seen, budget)
            if folder is not None:
                return folder, True
        ask = {"question": engine.ASKED, "lead": "The agent asks to see"} if asked else {}
        try:
            found = await asyncio.wait_for(
                scout(
                    where,
                    question,
                    self.s1,
                    budget,
                    allowance=self.allowance,
                    within=within,
                    use_outlines=not self.settings.walk,
                    **ask,
                ),
                self.settings.scout_timeout_s,
            )
        except Exception:  # System 1 down or slow: the caller has its own way out
            return None, False
        if found.s1_failed and self.settings.walk:
            return None, False
        prefix = self.prefix(root) + (f"{scope}/" if scope else "")
        best = found.chunks
        if asked:
            best = [c for c in best if not self.rt.look.seen.covers(prefix + c.path, c.start, c.end)]
        out = engine.Looked(method=found.method, s1_failed=found.s1_failed)
        out.parts = [engine.Part(prefix + c.path, c.start, c.end, c.name, c.text, c.p) for c in found.chunks]
        out.also = [f"{prefix}{c.path}:{c.start}-{c.end} {c.name}" for c in found.also]
        return out, bool(best) and best[0].score >= self.settings.search_sure

    async def run(self) -> None:
        """System 1's own step, the `search` move: a search for the request (`asked`). It runs as System 2's calls do (a job the
        user can stop, shown as it runs), but it is not in System 2's thread: what it finds reaches System 2 as a
        note with the next cue."""
        call = ToolCall(id=new_id(), name="search", arguments={"question": self.rt.request})
        self.searched = True
        self.counts["search"] = self.counts.get("search", 0) + 1
        await self.rt.start_batch(AssistantMessage(tool_calls=[call]), owner="search")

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
            found = await engine.look(self.cwd, question, None, seen, self.settings.look_budget)
        else:
            if found.method != "folder":  # a folder already excludes seen files
                found.parts = [p for p in found.parts if not seen.covers(p.path, p.start, p.end)]
            found.fit(self.settings.look_budget, seen)
        self.rt.look.report("s1", f"search: {question}", found)
        self.shown = bool(found.parts)
        self.unsure = found.unsure or not self.shown
        if self.shown:
            self.rt.look.oriented = True
        return found.text() or "The search found only code the agent has already been shown."

    def note(self, job: Job) -> str | None:
        """Share evidence and any uncertainty without handing file search over to command generation."""
        r = job.result
        if not job.attached or r is None or job.status != "done":
            return None
        if not self.shown:
            return prompts.SEARCHED_NOTHING_NOTE
        return (prompts.SEARCHED_UNSURE_NOTE if self.unsure else prompts.SEARCHED_NOTE).format(code=r.content)
