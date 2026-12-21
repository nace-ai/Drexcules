"""The index of a folder's documents, in `<folder>/.drexcules_workspace/`, built by a process of its own.

    index.sqlite   every document listed (path, size, mtime, state), and an FTS5 table of passages: one per page,
                   titled by its path and section, and one by name (and first page, once glimpsed) for a document
                   not read yet
    text/<path>.txt  each document's text, page-marked, for grep
    tables/          workbook tabs staged as CSV (the `sql` tool's views read them)
    ocr/             OCR boxes by file content, so no page is OCR'd twice

`build` is incremental: a file whose size and mtime are unchanged keeps its entry, removed files leave, the rest are
read again. It lists every document first (so a search can find one by its name at once); in a big folder it then
reads the first page of every PDF (its title and abstract, a tenth of the time of reading it whole); then it reads
them whole, the ones whose path matches the request first and small ones before big ones, committing each: readers
(the scout, `read`, `sql`) use whatever is in so far. SQLite's WAL lets them read while it writes. A file the reader crashed on (a native
OCR fault) is marked so the next build skips it.

Adapted in part from Nace's nace-harness (`intern/locate/index.py`, Apache-2.0): the sampled walk that tells a
folder of documents from one of code, the incremental build by size and mtime.
"""

from __future__ import annotations

import argparse
import contextlib
import itertools
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from drexcules.environment import git_executable, process_env
from drexcules.secret_files import secret
from drexcules.workspace import cache
from drexcules.workspace.extract import DOCUMENTS, INDEXED, Table, extract, retry_ocr
from drexcules.workspace.readers import Readers, first_page

HOME = ".drexcules_workspace"
DB = "index.sqlite"
VERSION = "1"
SAMPLE_FILES = 2000  # names a folder is judged by: enough to tell documents from code, quick even in a home folder
MAX_DOCUMENTS = 20_000
MAX_FILE_BYTES = 200 * 1024 * 1024
PAGE_MARK = "--- page {n}: {title} ---"
GLIMPSE_OVER = 100  # documents to read: past this, the first page of every PDF is read before any is read whole
GLIMPSE_TITLE = "the first page only: the rest is not read yet"
SKIP_DIRS = frozenset(
    {"node_modules", "__pycache__", "venv", "site-packages", "dist", "build", "target", "Library", "Applications"}
)
_WORD = re.compile(r"[^\W_]+")


def ignored(root: Path) -> frozenset[str]:
    """What git ignores under `root`, relative to it (a folder whole, as one entry): not the folder's own documents
    but copies, outputs and fixtures (in this repository, the 1,838 eval PDFs under `dev/`, which made every request
    of a session in it search arXiv papers). Empty outside a git work tree, and where `root` itself is ignored: a
    folder the user names is searched though git ignores it."""

    def git(*args: str) -> subprocess.CompletedProcess | None:
        try:
            return subprocess.run(
                [git_executable(), "-C", str(root), *args], env=process_env(), capture_output=True, timeout=30
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    done = git("ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z")
    if done is None or done.returncode != 0:
        return frozenset()
    names = frozenset(n.rstrip("/") for n in done.stdout.decode(errors="replace").split("\0") if n)
    if (
        "" in names
        or "." in names
        or ((root_ignored := git("check-ignore", "-q", str(root))) and not root_ignored.returncode)
    ):
        return frozenset()
    return names


def walk(root: Path, *, dotfiles: bool = False) -> Iterator[tuple[str, os.stat_result]]:
    """List project files and metadata, excluding hidden directories, tool caches and ignored paths.

    The receipt also needs to know about hidden files a command creates. Content search
    and indexing leave those files alone.
    """
    skip = ignored(root)
    for folder, dirs, files in os.walk(root):
        rel_folder = os.path.relpath(folder, root).replace(os.sep, "/")
        under = "" if rel_folder == "." else rel_folder + "/"
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".") and d not in SKIP_DIRS and not d.endswith(".noindex") and under + d not in skip
        )
        if "CACHEDIR.TAG" in files and folder != str(root):
            dirs[:] = []
            continue
        for name in sorted(files):
            if (not dotfiles and name.startswith(".")) or under + name in skip or secret(name):
                continue
            path = os.path.join(folder, name)
            with contextlib.suppress(OSError):
                st = os.lstat(path)
                if not stat.S_ISREG(st.st_mode):
                    continue
                yield os.path.relpath(path, root).replace(os.sep, "/"), st


def sample(root: Path, limit: int = SAMPLE_FILES) -> list[str]:
    return [rel for rel, _ in itertools.islice(walk(root), limit)]


def needs_index(root: Path) -> bool:
    """Whether the folder holds documents grep cannot read: by the first SAMPLE_FILES names, as nace-harness does."""
    return any(Path(rel).suffix.lower() in DOCUMENTS for rel in sample(root))


def database(home: Path) -> Path:
    for suffix in ("-wal", "-shm", "-journal"):
        cache.file(home, DB + suffix)
    return cache.file(home, DB)


def connect(root: Path) -> sqlite3.Connection:
    home = root / HOME
    cache.ensure(home)
    con = sqlite3.connect(database(home), timeout=10)
    con.execute("PRAGMA trusted_schema=OFF")
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER, state TEXT,
            pages INTEGER DEFAULT 0, note TEXT DEFAULT '', tables TEXT DEFAULT '[]', titles TEXT DEFAULT '[]');
        CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(path UNINDEXED, page UNINDEXED, title, body,
            tokenize='unicode61 remove_diacritics 2');
        """
    )
    version = con.execute("SELECT value FROM meta WHERE key='version'").fetchone()
    if version is None or version[0] != VERSION:
        con.executescript("DELETE FROM files; DELETE FROM passages;")
        con.execute("INSERT OR REPLACE INTO meta VALUES('version', ?)", (VERSION,))
        con.commit()
    return con


def _name_words(rel: str) -> str:
    return " ".join(_WORD.findall(rel))


def build(root: Path, first: list[str] | None = None, out=sys.stdout) -> None:
    """Index the documents under `root`, those whose path holds a word of `first` before the rest."""
    started = time.monotonic()
    root = root.resolve()
    con = connect(root)
    home = root / HOME
    listed: dict[str, os.stat_result] = {}
    oversized = 0
    capped = False
    for rel, st in walk(root):
        if Path(rel).suffix.lower() not in INDEXED:
            continue
        if st.st_size > MAX_FILE_BYTES:
            oversized += 1
            continue
        if len(listed) >= MAX_DOCUMENTS:
            capped = True
            break
        listed[rel] = st
    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES(?,?)",
        [("oversized", str(oversized)), ("capped", str(int(capped)))],
    )
    known = {
        p: (s, m, state, note)
        for p, s, m, state, note in con.execute("SELECT path, size, mtime_ns, state, note FROM files")
    }
    for rel in set(known) - set(listed):
        _forget(con, home, rel)
    todo: list[str] = []
    # path is UNINDEXED in FTS5. Keep the row ID of each placeholder so updating
    # its preview or replacing it with full pages never scans the whole corpus.
    placeholders = {}
    if any(state == "listed" for _, _, state, _ in known.values()):
        placeholders.update(con.execute("SELECT path,rowid FROM passages WHERE page=0"))
    for rel, st in listed.items():
        size, mtime, state, note = known.get(rel, (None, None, None, ""))
        refresh = state == "indexed" and rel.lower().endswith(".pdf") and retry_ocr(note)
        if (size, mtime) == (st.st_size, st.st_mtime_ns) and not refresh:
            if state == "started":  # the reader died on it last time: do not die on it again
                con.execute("UPDATE files SET state='failed', note='the reader crashed on it' WHERE path=?", (rel,))
            elif state == "listed":
                todo.append(rel)
            continue
        if rel in known:
            _forget(con, home, rel)
        con.execute(
            "INSERT INTO files(path, size, mtime_ns, state) VALUES(?, ?, ?, 'listed')",
            (rel, st.st_size, st.st_mtime_ns),
        )
        cursor = con.execute("INSERT INTO passages VALUES(?, 0, ?, '')", (rel, _name_words(rel)))
        placeholders[rel] = cursor.lastrowid
        todo.append(rel)
    con.execute("INSERT OR REPLACE INTO meta VALUES('done', '0')")
    con.execute("INSERT OR REPLACE INTO meta VALUES('glimpsed', '0')")
    con.commit()
    print(f"listed {len(listed)} documents, {len(todo)} to read", file=out, flush=True)
    pdfs = [rel for rel in todo if rel.lower().endswith(".pdf")]
    words = {w.lower() for w in (first or []) if len(w) >= 3}

    def priority(rel: str) -> tuple[int, int]:
        hits = sum(1 for w in _WORD.findall(rel.lower()) if any(w.startswith(x) or x.startswith(w) for x in words))
        return (-hits, listed[rel].st_size)

    todo.sort(key=priority)
    with Readers(root, pdfs) as readers:
        if pdfs and len(todo) > GLIMPSE_OVER:
            _glimpse(con, root, home, pdfs, placeholders, readers, out)
        _read_all(con, root, home, todo, placeholders, readers, out)
    con.execute("INSERT OR REPLACE INTO meta VALUES('done', '1')")
    con.commit()
    coverage = _coverage(con)
    con.close()
    print(
        f"done: {coverage.read} indexed{coverage.limits()} in {time.monotonic() - started:.1f}s", file=out, flush=True
    )


def _publish_text(home: Path, rel: str, body: str) -> None:
    # The extra text copy is for grep. A path too long for a .txt suffix
    # or a redirected cache directory need not break the searchable index.
    with contextlib.suppress(OSError):
        cache.publish(home, f"text/{rel}.txt", body)


def _read_all(
    con: sqlite3.Connection,
    root: Path,
    home: Path,
    todo: list[str],
    placeholders: dict[str, int],
    readers: Readers,
    out,
) -> None:
    work = readers.prepare(todo, partial(extract, root=root, home=home))
    for n, (rel, future) in enumerate(work, 1):
        if future is None:
            con.execute("UPDATE files SET state='started' WHERE path=?", (rel,))
            con.commit()
        try:
            doc = future.result() if future is not None else extract(root / rel, root, home)
        except Exception as e:  # one unreadable file costs that file
            con.execute("UPDATE files SET state='failed', note=? WHERE path=?", (f"{type(e).__name__}: {e}"[:300], rel))
            con.commit()
            print(f"failed {n}/{len(todo)} {rel}: {type(e).__name__}", file=out, flush=True)
            continue
        _publish_text(
            home,
            rel,
            "\n\n".join(
                f"{PAGE_MARK.format(n=i, title=t)}\n{p}"
                for i, (p, t) in enumerate(zip(doc.pages, doc.titles, strict=True), 1)
            ),
        )
        con.execute("DELETE FROM passages WHERE rowid=? AND path=?", (placeholders.get(rel), rel))
        con.executemany(
            "INSERT INTO passages VALUES(?, ?, ?, ?)",
            [
                (rel, i, f"{_name_words(rel)} {t}", p)
                for i, (p, t) in enumerate(zip(doc.pages, doc.titles, strict=True), 1)
            ],
        )
        con.execute(
            "UPDATE files SET state='indexed', pages=?, note=?, tables=?, titles=? WHERE path=?",
            (len(doc.pages), doc.note, json.dumps([t.to_json() for t in doc.tables]), json.dumps(doc.titles), rel),
        )
        con.commit()
        print(f"read {n}/{len(todo)} {rel} ({doc.note})", file=out, flush=True)


def _glimpse(
    con: sqlite3.Connection,
    root: Path,
    home: Path,
    pdfs: list[str],
    placeholders: dict[str, int],
    readers: Readers,
    out,
) -> None:
    """The first page of each PDF into its name's passage (and its text file, for grep), before any is read whole:
    in a folder of hundreds, a search finds a paper by its title and abstract in seconds, not minutes."""
    started, n = time.monotonic(), 0
    for rel, future in readers.prepare(pdfs, first_page):
        try:
            first = future.result() if future is not None else first_page(root / rel)
        except Exception:  # an unreadable file is the full read's to report
            continue
        if not first:
            continue
        con.execute(
            "UPDATE passages SET body=? WHERE rowid=? AND path=? AND page=0", (first, placeholders.get(rel), rel)
        )
        _publish_text(home, rel, f"{PAGE_MARK.format(n=1, title=GLIMPSE_TITLE)}\n{first}\n")
        n += 1
        if n % 50 == 0:
            con.commit()
    con.execute("INSERT OR REPLACE INTO meta VALUES('glimpsed', '1')")
    con.commit()
    print(f"glimpsed: the first page of {n} PDFs in {time.monotonic() - started:.1f}s", file=out, flush=True)


def _forget(con: sqlite3.Connection, home: Path, rel: str) -> None:
    con.execute("DELETE FROM files WHERE path=?", (rel,))
    con.execute("DELETE FROM passages WHERE path=?", (rel,))
    with contextlib.suppress(OSError):
        cache.file(home, f"text/{rel}.txt").unlink()


# ------------------------------------------------------------------ reading
@dataclass
class Hit:
    path: str
    page: int  # 0: the document is not read yet: known by its name, and its first page once glimpsed (the body)
    title: str
    body: str
    rank: float  # bm25: lower is better
    snippet: str = ""  # FTS window around matching terms, for judging long passages


@dataclass(frozen=True)
class Coverage:
    read: int = 0
    listed: int = 0
    done: bool = False
    failed: int = 0
    oversized: int = 0
    capped: bool = False
    glimpsed: bool = False

    def limits(self) -> str:
        notes = []
        if self.failed:
            notes.append(f"{self.failed} failed")
        if self.oversized:
            notes.append(f"{self.oversized} oversized")
        if self.capped:
            notes.append("file limit reached")
        return "".join(f", {note}" for note in notes)


def _coverage(con: sqlite3.Connection) -> Coverage:
    meta = dict(con.execute("SELECT key,value FROM meta"))
    states = dict(con.execute("SELECT state,count(*) FROM files GROUP BY state"))
    return Coverage(
        read=states.get("indexed", 0),
        listed=sum(states.values()),
        done=meta.get("done") == "1",
        failed=states.get("failed", 0),
        oversized=int(meta.get("oversized", "0")),
        capped=meta.get("capped") == "1",
        glimpsed=meta.get("glimpsed") == "1",
    )


def _tables(raw: str) -> list[Table]:
    try:
        entries = json.loads(raw)
        for entry in entries:
            entry.pop("select", None)  # older caches held SQL text
        return [Table(**entry) for entry in entries]
    except (TypeError, ValueError, AttributeError, RecursionError):
        return []


class Index:
    """The reading side: what is indexed so far."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.path = self.root / HOME / DB

    def exists(self) -> bool:
        try:
            return database(self.path.parent).is_file()
        except OSError:
            return False

    @contextlib.contextmanager
    def _snapshot(self) -> Iterator[sqlite3.Connection]:
        """Read metadata and content from the same generation of the background index."""
        path = database(self.path.parent)
        with contextlib.closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1)) as con:
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("BEGIN")
            yield con

    def coverage(self) -> Coverage:
        if self.exists():
            with contextlib.suppress(sqlite3.Error, OSError, ValueError, TypeError), self._snapshot() as con:
                return _coverage(con)
        return Coverage()  # the background writer may not have created the tables yet

    def progress(self) -> tuple[int, int, bool]:
        """(successfully indexed, listed, finished). A finished build can include failures."""
        c = self.coverage()
        return c.read, c.listed, c.done

    def glimpsed(self) -> bool:
        return self.coverage().glimpsed

    def _current(self, rel: str, size: int, mtime: int) -> bool:
        """The last successful index build may predate a change in this session."""
        if not isinstance(rel, str):
            return False
        path = self.root / rel
        try:
            if not path.is_relative_to(self.root) or path.resolve() != path or secret(rel):
                return False
            st = path.stat()
            return stat.S_ISREG(st.st_mode) and (size, mtime) == (st.st_size, st.st_mtime_ns)
        except (OSError, RuntimeError, ValueError):
            return False

    def entry(self, rel: str) -> dict | None:
        """The file's entry when it is read and unchanged since."""
        if not self.exists():
            return None
        try:
            with self._snapshot() as con:
                row = con.execute(
                    "SELECT size, mtime_ns, state, pages, note, tables, titles FROM files WHERE path=?", (rel,)
                ).fetchone()
                if row is None or row[2] != "indexed" or not self._current(rel, row[0], row[1]):
                    return None
                if rel.lower().endswith(".pdf") and retry_ocr(row[4]):
                    return None
                titles = json.loads(row[6])
                if not isinstance(titles, list) or len(titles) != row[3] or not all(isinstance(t, str) for t in titles):
                    return None
                pages = [
                    b for (b,) in con.execute("SELECT body FROM passages WHERE path=? AND page>0 ORDER BY page", (rel,))
                ]
        except (sqlite3.Error, OSError, ValueError, TypeError, RecursionError):
            return None
        if len(pages) != len(titles) or not all(isinstance(b, str) for b in pages):
            return None
        return {"pages": pages, "titles": titles, "note": row[4], "tables": _tables(row[5])}

    def table_files(self) -> dict[str, list[Table]]:
        """One metadata query for all sheets, without reading their text pages."""
        if not self.exists():
            return {}
        try:
            with self._snapshot() as con:
                rows = con.execute(
                    "SELECT path,size,mtime_ns,tables FROM files WHERE state='indexed' AND tables != '[]'"
                ).fetchall()
        except (sqlite3.Error, OSError):
            return {}
        return {path: _tables(raw) for path, size, mtime, raw in rows if self._current(path, size, mtime)}

    def tables(self) -> list[Table]:
        return [t for tables in self.table_files().values() for t in tables]

    def search(self, words: list[str], limit: int = 80) -> list[Hit]:
        """Passages holding any of `words` (a word ending in * matches as a prefix), best first by BM25 (title words
        count double)."""
        terms = []
        for w in words:
            prefix = w.endswith("*")
            for part in _WORD.findall(w.rstrip("*")):
                if len(part) >= 2:
                    terms.append(f'"{part}"' + ("*" if prefix else ""))
        if not terms or not self.exists():
            return []
        query = " OR ".join(dict.fromkeys(terms))
        try:
            with self._snapshot() as con:
                rows = con.execute(
                    "SELECT passages.path, page, title, body, bm25(passages, 0, 0, 2.0, 1.0) AS r, size, mtime_ns "
                    ", snippet(passages, 3, '', '', ' … ', 48) "
                    "FROM passages JOIN files ON files.path=passages.path "
                    "WHERE passages MATCH ? AND files.state!='failed' ORDER BY r LIMIT ?",
                    (query, limit),
                ).fetchall()
        except (sqlite3.Error, OSError):
            return []
        return [
            Hit(p, int(n), t, b, r, snippet)
            for p, n, t, b, r, size, mtime, snippet in rows
            if self._current(p, size, mtime)
        ]


def find_home(path: Path) -> Path | None:
    """The folder whose index covers `path`: the nearest one up with a `.drexcules_workspace`."""
    for folder in [path, *path.parents]:
        if Index(folder).exists():
            return folder
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m drexcules.workspace", description="index a folder's documents")
    p.add_argument("folder", type=Path)
    p.add_argument("--first", nargs="*", default=[], help="words: documents whose path holds one are read first")
    args = p.parse_args(argv)
    build(args.folder, args.first)
    return 0
