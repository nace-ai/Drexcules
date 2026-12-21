"""The indexes of the directories searched in a session, each kept fresh (`Store`), and how a result reads
(`_entries`, `_walked`). Intern's `locate/store.py` without its tool and extension classes: here the search is not a
tool the agent calls but System 1's own step (`abilities/search/__init__.py`).

An index is built on its own when missing or stale (it never calls a model) and refreshed after any step that may
have changed files. A build reports its progress as `indexing` events.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import TYPE_CHECKING

from drexcules.abilities.search.locate.index import INDEX_FILE, TooManyFiles
from drexcules.environment import git_executable, process_env

if TYPE_CHECKING:
    from drexcules.abilities.search.client import DecisionClient
    from drexcules.abilities.search.locate.index import Index, Processors
    from drexcules.abilities.search.locate.search import Place, Walk

EventSink = Callable[[dict], None]

#: Tools after which files may differ from the index.
CHANGING_TOOLS = frozenset({"write", "edit", "bash"})
PLACES_SHOWN = 10
FILES_SHOWN = 8
#: What a place's hint opens: the best place with READ_MARGIN lines above and below (the class line and imports
#: a fix needs; a symbol-tight slice had the agent paging up for them), at most READ_LIMIT lines; a file of up to
#: WHOLE_FILE lines whole. The file's other places are named on the entry, not opened.
WHOLE_FILE = 60
READ_MARGIN = 15
READ_LIMIT = 200
MORE_SHOWN = 3


class NoIndex(Exception):
    """No index at the store's root, and the store does not build one on its own."""


def moved_home(root: Path, folder: str, moved_from: str | None) -> Path:
    """``root / folder``, after moving an index kept under the folder's earlier name there."""
    home = root / folder
    if moved_from and not home.exists() and (old := root / moved_from).is_dir():
        old.rename(home)
    return home


class Store:
    """The indexes of the directories searched in a run, each kept fresh, with the processors that build them and
    the home each lives in (``folder`` under its root). ``auto``: build when missing, else only when `build` is
    called (the index tool)."""

    def __init__(
        self,
        processors: Processors,
        name: str,
        install: str,
        folder: str,
        auto: bool = True,
        moved_from: str | None = None,
    ) -> None:
        self.processors = processors
        self.name = name
        self.install = install
        self.folder = folder
        self.moved_from = moved_from
        """The home's earlier name: an index found there is moved to ``folder`` the first time its root is opened."""
        self.auto = auto
        self.root: Path | None = None
        """The root searched when the agent names no other: the working directory until the index tool builds one."""
        self.indexes: dict[Path, Index] = {}
        self.saved: dict[Path, int | None] = {}
        """When each open index's file was last written, as this store loaded or built it: another session in the same
        folder may refresh it since, and that index is taken up rather than rebuilt from this store's older copy."""
        self.fresh: set[Path] = set()
        """Roots whose index was checked against their files since the last tool that may have changed files."""
        self.too_many: set[Path] = set()
        """Roots past MAX_FILES: not walked again (a home folder's walk takes seconds, before every run)."""
        self.apart: set[Path] = set()
        """Roots never indexed whole, as their extension decides (code search: a folder that is not a repository and
        holds some): a scope under one is searched in the repository holding it, from that repository's own index."""
        self.decisions: DecisionClient | None = None
        self.emit: EventSink | None = None
        """The run's event sink: a build reports its progress there as `indexing` events (the stderr bar is for
        runs without one)."""
        self._lock = asyncio.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._working: set[asyncio.Task[Index]] = set()

    def home(self, root: Path) -> Path:
        return moved_home(root, self.folder, self.moved_from)

    def mark_dirty(self) -> None:
        self.fresh.clear()

    async def ready(self, cwd: Path, root: Path | None = None) -> Index:
        """The index of ``root``, by default the store's root (``cwd`` until an index tool or a build names another),
        refreshed first when files changed. Raises ImportError without the extra, NoIndex when there is none and the
        store does not build on its own."""

        async def work() -> Index:
            async with self._lock:
                self._loop = asyncio.get_running_loop()
                return await asyncio.to_thread(self._ensure, root or self.root or cwd, False)

        return await self._kept(work())

    async def build(self, root: Path) -> Index:
        """Build or refresh the index of ``root``, which becomes the store's root."""

        async def work() -> Index:
            async with self._lock:
                self._loop = asyncio.get_running_loop()
                return await asyncio.to_thread(self._ensure, root, True)

        return await self._kept(work())

    async def _kept(self, work: Coroutine[object, object, Index]) -> Index:
        """The work's result. A caller that is cancelled (its run was aborted) stops waiting, and the work goes on: a
        build is a thread, which nothing stops, so it ends and its index is kept, and it holds the lock until then, so
        the next caller waits for it and never builds beside it into the same folder."""
        task = asyncio.create_task(work)
        self._working.add(task)
        task.add_done_callback(self._working.discard)
        task.add_done_callback(lambda t: t.cancelled() or t.exception())  # an error nobody waited for is not a warning
        return await asyncio.shield(task)

    def _progress(self, root: Path) -> tuple[Callable[[int, int], None], Callable[[bool], None]]:
        """How a build reports: `indexing` events on the run's loop when there is a sink (a few a second, and one
        with `finished` and the files read when it built and read any), else the bar on stderr. Returns the callback
        and what to call when the build ends, with whether it built."""
        from drexcules.abilities.search.locate import index as wi

        emit, loop = self.emit, self._loop
        if emit is None or loop is None:
            bar = wi.Progress(f"{self.name}: indexing {root.name}")
            return bar, lambda built: bar.close()

        started = time.perf_counter()
        last = [0.0, 0, 0]  # when last sent, done, total
        kept: list[int] = []  # files kept unchanged: `done` counts on from them, so the first call gives it

        def send(done: int, total: int, finished: bool) -> None:
            event = {
                "type": "indexing",
                "name": self.name,
                "root": str(root),
                "done": done,
                "total": total,
                "finished": finished,
                "duration_ms": round((time.perf_counter() - started) * 1000) if finished else None,
                "read": done - kept[0] if finished else None,
            }
            loop.call_soon_threadsafe(emit, event)

        def progress(done: int, total: int) -> None:
            now = time.perf_counter()
            if not kept:
                kept.append(done - 1)
            last[1], last[2] = done, total
            if now - last[0] >= wi.REDRAW_S or done == 1:
                last[0] = now
                send(done, total, False)

        def ended(built: bool) -> None:
            # Only a build that read a file says it finished: a failed one never began, and a refresh that only
            # dropped removed files has nothing to show (it would read "Indexed 0 files").
            if built and kept:
                send(last[1], last[2], True)

        return progress, ended

    def _ensure(self, root: Path, build: bool) -> Index:
        from drexcules.abilities.search.locate import index as wi

        root = root.resolve()
        if root in self.too_many:
            raise TooManyFiles(root)
        index = self.indexes.get(root)
        if index is None or (root not in self.fresh and self._written(root) != self.saved.get(root)):
            index = wi.load(self.home(root)) or index  # another session's refresh, else what this store has
            self.saved[root] = self._written(root)
            self.fresh.discard(root)
        if index is None and not (build or self.auto):
            raise NoIndex(root)
        if root not in self.fresh:
            if index is None or wi.stale(root, index, self.processors):
                # with a sink the `indexing` events say it; a line on stderr would land in a terminal UI
                quiet = self.emit is not None
                report = lambda line: None if quiet else print(f"{self.name}: {line}", file=sys.stderr)  # noqa: E731
                progress, ended = self._progress(root)
                built = False
                try:
                    index = wi.build(
                        root, self.home(root), processors=self.processors, report=report, progress=progress
                    )
                    self.saved[root] = self._written(root)
                    built = True
                except TooManyFiles:
                    self.too_many.add(root)
                    raise
                finally:
                    ended(built)
            self.fresh.add(root)
        assert index is not None
        self.indexes[root] = index
        if build:
            self.root = root
        return index

    def _written(self, root: Path) -> int | None:
        """When the index file of ``root`` was last written, None when there is none."""
        try:
            return (self.home(root) / INDEX_FILE).stat().st_mtime_ns
        except OSError:
            return None

    def place(self, scope: str | None, cwd: Path) -> tuple[Path | None, str | None]:
        """The root to search and the scope within it, for a ``scope`` the agent gave relative to ``cwd`` or absolute.
        Under the store's root it is a scope there (root None: the default); elsewhere, another repository the agent
        was asked about, the root is the git work tree holding it (else the folder itself), indexed on first use and
        kept in its own home like any index. Under a root too big to index (a home folder holding the repository
        asked about), or one searched apart (`apart`), it is searched as elsewhere, in its own work tree, or the
        folder itself when that tree is the big root or holds it. Where the root has no index and a folder from the
        scope up to the root has one (built in an earlier run), that folder is the root: its index is used, refreshed
        if stale, not rebuilt at the root.
        Raises FileNotFoundError for a path that does not exist, here or elsewhere: searched, it would read as a
        folder the index has nothing in."""
        if not scope:
            return None, None
        base = (self.root or cwd).resolve()
        target = (cwd / scope).resolve()
        if not target.exists():
            raise FileNotFoundError(scope)
        folder = target if target.is_dir() else target.parent
        inside = target.is_relative_to(base)
        if inside and not self.indexed(base) and (own := self.indexed_from(folder, base)) is not None:
            within = target.relative_to(own).as_posix()
            return own, None if within == "." else within
        if inside and base not in self.too_many and base not in self.apart:
            within = target.relative_to(base).as_posix()
            return None, None if within == "." else within
        try:
            git = subprocess.run(
                [git_executable(), "rev-parse", "--show-toplevel"],
                env=process_env(),
                cwd=folder,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            git = None
        top = Path(git.stdout.strip()).resolve() if git is not None and git.returncode == 0 else None
        root = folder if top is None or (inside and base.is_relative_to(top)) else top
        within = target.relative_to(root).as_posix()
        return root, None if within == "." else within

    def indexed(self, root: Path) -> bool:
        """Whether ``root`` has an index: open in this run, or saved in its home by an earlier one."""
        return root in self.indexes or (self.home(root) / INDEX_FILE).is_file()

    def indexed_from(self, folder: Path, base: Path) -> Path | None:
        """The nearest folder from ``folder`` up to ``base`` (not ``base`` itself) that has an index, if any."""
        while folder != base and folder.is_relative_to(base):
            if self.indexed(folder):
                return folder
            folder = folder.parent
        return None


def _walked(walk: Walk | None, asks: int) -> str:
    """How far an empty search got, so a walk that stopped at its first level reads differently from one that judged
    its files and found nothing."""
    if walk is None or not walk.in_scope:
        return "The index holds no file there (what git ignores is not indexed)."
    said = (
        f"The walk started at {walk.start}, opened {_count(walk.opened, 'folder or group', 'folders or groups')} "
        f"down {_count(walk.depth, 'level', 'levels')} and judged {_count(walk.files, 'file', 'files')}, in "
        f"{_count(asks, 'ask', 'asks')}"
    )
    if walk.left is not None:
        said += f"; the best folder it did not enter was {walk.left.label} ({walk.left.score:.2f})"
    return said + "."


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _excerpt(index: Index, place: Place, chars: int) -> str:
    """The text of ``place`` (its pages, or its lines) as the index derived it, or a table's rows and column profile,
    cut at ``chars``, indented."""
    from drexcules.abilities.search.locate.index import DERIVED_DIR, pages_of

    entry = index.files.get(place.path)
    if entry is not None and place.table:  # a table: its columns, as a page shows its text
        info = next((t for t in entry.tables if t.name == place.table), None)
        if info is None or not info.profile:
            return ""
        text = f"{info.rows:,} rows × {len(info.columns)} columns:\n{info.profile}"
        cut = text[:chars] + (f"\n[... {len(text) - chars} more characters: DESCRIBE it]" if len(text) > chars else "")
        return "\n".join("   | " + line for line in cut.splitlines())
    if entry is None or place.key is None or not entry.derived:
        return ""
    try:
        derived = (index.home / DERIVED_DIR / entry.derived).read_text(errors="replace")
    except OSError:
        return ""
    if entry.unit == "page":
        text = "\n".join(pages_of(derived)[place.start - 1 : place.end])
    else:
        text = "\n".join(derived.splitlines()[place.start - 1 : place.end])
    text = text.strip()
    if not text:
        return ""
    cut = text[:chars] + (f"\n[... {len(text) - chars} more characters: read it]" if len(text) > chars else "")
    return "\n".join("   | " + line for line in cut.splitlines())


def _relative(path: Path, cwd: Path) -> str:
    """``path`` as the agent names it from ``cwd`` (pure path arithmetic, no filesystem)."""
    try:
        return path.resolve().relative_to(cwd.resolve()).as_posix() or "."
    except ValueError:
        return str(path)


def _entries(places: list[Place], index: Index) -> list[tuple[str, float, str]]:
    """The places as one entry per file (or table): the best place, where, with the file's other places named;
    the score; one hint that opens the best place with margin, or a tiny file whole."""
    groups: dict[tuple[str, str | None], list[Place]] = {}
    for place in places:  # in rank order, so a group's first place is its best
        groups.setdefault((place.path, place.table), []).append(place)
    out: list[tuple[str, float, str]] = []
    for (path, table), group in groups.items():
        best, score = group[0], group[0].score
        if table or best.key is None:
            out.append((best.where, score, best.hint))
            continue
        others = [p for p in group[1:] if p.key is not None]
        more = f"; {len(others)} more here: " + ", ".join(_span(p) for p in others[:MORE_SHOWN]) if others else ""
        if best.unit == "page":
            out.append((f"{path}  {_span(best)}{more}", score, best.hint))
            continue
        entry = index.files.get(path)
        if entry is not None and entry.units <= WHOLE_FILE:
            hint = f"read {path}"
        else:
            offset = max(1, best.start - READ_MARGIN)
            hint = f"read {path} offset={offset} limit={min(best.end + READ_MARGIN - offset + 1, READ_LIMIT)}"
        out.append((f"{path}  {_span(best)}{more}", score, hint))
    return out


def _span(place: Place) -> str:
    if place.unit == "page":
        return f"page {place.start}" if place.start == place.end else f"pages {place.start}-{place.end}"
    return f"{place.title} ({place.start}-{place.end})"
