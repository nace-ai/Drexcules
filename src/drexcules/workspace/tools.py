"""`read` for documents (by page or tab) and `sql` over a folder's tables. Both work on any document whether the
index has read it yet or not: what the index holds saves the extraction, nothing more. Statement checks after
nace-harness's `sql` tool (`intern/extensions/workspace/tools.py`, Apache-2.0)."""

from __future__ import annotations

import os
import re
import tempfile
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

from drexcules.workspace import cache
from drexcules.workspace.extract import (
    DOCUMENTS,
    INSTALL,
    TABLE_FILES,
    WORKBOOKS,
    Doc,
    Table,
    connect,
    extract,
    file_name,
    missing,
    table_name,
    view,
)
from drexcules.workspace.index import HOME, Index, find_home, walk

READ_CHARS = 16_000  # pages a `read` without pages= shows at most
SQL_ROWS = 50
TABLE_SCAN_FILES = 5000
ALLOWED = frozenset({"SELECT", "EXPLAIN", "CREATE", "DROP", "INSERT", "UPDATE", "DELETE"})  # the in-memory db only
_SECRET = re.compile(r"^\s*create\s+(?:or\s+replace\s+)?(?:persistent\s+|temporary\s+|temp\s+)?secret\b", re.I)
_RANGE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$")


def is_document(path: Path) -> bool:
    return path.suffix.lower() in DOCUMENTS


@lru_cache(maxsize=8)
def _extract(path: Path, root: Path, size: int, mtime: int, *, for_sql: bool = False) -> Doc:
    if for_sql or path.suffix.lower() not in WORKBOOKS | {".pdf"}:
        return extract(path, root, root / HOME)
    # A direct read should also work on a read-only mount. Stage sheets and OCR away
    # from the original. The rendered pages stay in memory for follow-up lookups.
    with tempfile.TemporaryDirectory(prefix="drexcules-read-") as scratch:
        return extract(path, root, Path(scratch))


def _doc(path: Path, cwd: Path) -> tuple[Doc, str]:
    """The document's pages: from the index when it has read the file as it is now, else extracted here."""
    root = find_home(path.parent) or (cwd if path.is_relative_to(cwd) else path.parent)
    rel = path.relative_to(root).as_posix()
    if entry := Index(root).entry(rel):
        return Doc(entry["pages"], entry["titles"], entry["tables"], entry["note"]), "index"
    st = path.stat()
    return _extract(path, root, st.st_size, st.st_mtime_ns), "read now"


def _pages(spec: str, count: int) -> list[int]:
    out: list[int] = []
    for part in str(spec).split(","):
        if m := _RANGE.match(part):
            try:
                a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            except ValueError:
                continue
            out.extend(range(max(1, a), min(b, count) + 1))
    return out


def read_document(path: Path, cwd: Path, pages: object = None, tab: object = None) -> tuple[bool, str]:
    """(ok, text): the document's pages, each under a `--- page n: title ---` line."""
    if need := missing():
        return False, f"reading {path.suffix} files needs {', '.join(need)}: {INSTALL}"
    doc, _ = _doc(path, cwd)
    count = len(doc.pages)
    if tab:
        want = str(tab).strip().lower()
        chosen = [i + 1 for i, t in enumerate(doc.titles) if t.lower().removeprefix("tab ").split(":")[0] == want]
        if not chosen:
            tabs = ", ".join(t.removeprefix("tab ").split(":")[0] for t in doc.titles)
            return False, f"no tab {tab!r} in {path.name}; its tabs: {tabs}"
    elif pages:
        chosen = _pages(str(pages), count)
        if not chosen:
            return False, f"no page {pages} in {path.name}: it has {count}"
    else:
        chosen = list(range(1, count + 1))
    out, used, shown = [f"{path.name}: {doc.note}"], 0, 0
    for n in chosen:
        text = doc.pages[n - 1]
        if used and used + len(text) > READ_CHARS:
            break
        title = re.sub(r"^(?:page|part) \d+:?\s*", "", doc.titles[n - 1])
        out.append(f"--- page {n}" + (f": {title}" if title else "") + f" ---\n{text}")
        used += len(text)
        shown += 1
    if shown < len(chosen):
        rest = chosen[shown:]
        out.append(f'[{len(rest)} more pages; read on with pages="{rest[0]}-{rest[-1]}"]')
    return True, "\n\n".join(out)


def _sheets(root: Path, rel: str, st: os.stat_result, cached: list[Table]) -> list[tuple[str, Path]]:
    """Pair tab names with verified local CSVs. Never use SQL from an index."""

    def sheets(tables: list[Table]) -> list[tuple[str, Path]]:
        out = []
        for table in tables:
            if (
                not isinstance(table.sheet, int)
                or table.sheet <= 0
                or not isinstance(table.source, str)
                or not table.source.startswith(rel + "#")
            ):
                return []
            path = cache.file(root / HOME, f"tables/{rel}.{table.sheet}.csv")
            if not path.is_file():
                return []
            name = table_name(rel, table.source[len(rel) + 1 :])
            out.append((name, path))
        return out

    if found := sheets(cached):
        return found
    doc = _extract(root / rel, root, st.st_size, st.st_mtime_ns, for_sql=True)
    if found := sheets(doc.tables):
        return found
    if not doc.tables:
        return []
    # A user may delete the cache without changing the workbook.
    return sheets(extract(root / rel, root, root / HOME).tables)


class SqlSession:
    """Views over currently visible data files. Keep scratch tables while the file set is unchanged."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.con: Any = None
        self.lock = threading.Lock()
        self.views: dict[str, tuple[Path, bool]] = {}

    def _tables(self) -> dict[str, tuple[Path, bool]]:
        tables = {}

        def add(name: str, path: Path, sheet: bool) -> None:
            suffix = 2
            key = name
            while key in tables:
                key = f"{name}_{suffix}"
                suffix += 1
            tables[key] = (path, sheet)

        cached = None
        for n, (rel, st) in enumerate(walk(self.root)):
            if n >= TABLE_SCAN_FILES:
                break
            path = self.root / rel
            suffix = path.suffix.lower()
            if suffix in WORKBOOKS:
                try:
                    if cached is None:
                        cached = Index(self.root).table_files()
                    for name, staged in _sheets(self.root, rel, st, cached.get(rel, [])):
                        add(name, staged, True)
                except Exception:  # an unreadable sheet need not block queries of the others
                    continue
            elif suffix in TABLE_FILES:
                add(file_name(path, self.root), path, False)
        return tables

    def run(self, query: str, limit: int = SQL_ROWS) -> tuple[bool, str]:
        if need := missing():
            return False, f"sql needs {', '.join(need)}: {INSTALL}"
        # Concurrent read-only calls can share this session, never a cursor.
        with self.lock:
            return self._run(query, limit)

    def _run(self, query: str, limit: int) -> tuple[bool, str]:
        import duckdb

        tables = self._tables()
        if self.con is None or tables != self.views:
            # DuckDB freezes allowed_paths once external access is disabled.
            # Recreate the connection on additions and removals so a removed
            # file (or a new symlink in its place) is no longer accessible.
            if self.con is not None:
                self.con.close()
                self.con = None
            self.con = connect(self.root, [path for path, _ in tables.values()])
            self.views = {}
            for name, (path, sheet) in tables.items():
                try:
                    view(self.con, name, path, sheet=sheet)
                    self.views[name] = path, sheet
                except duckdb.Error:
                    continue
        try:
            statements = self.con.extract_statements(query)
        except duckdb.Error as e:
            return False, f"{type(e).__name__}: {e}"[:1200]
        refused = {s.type.name for s in statements} - ALLOWED
        if any(_SECRET.match(s.query) for s in statements):
            refused.add("CREATE SECRET")
        if refused:
            return (
                False,
                f"sql runs queries, not {', '.join(sorted(refused))}: it cannot write files or change settings",
            )
        out = []
        for s in statements:
            try:
                cur = self.con.execute(s.query)
                columns = [str(d[0]) for d in cur.description or []]
                rows = cur.fetchmany(limit + 1) if columns else []
            except duckdb.Error as e:
                names = ", ".join(sorted(self.views))
                return False, f"{type(e).__name__}: {e}"[:1200] + f"\n\nTables: {names}"
            if not columns:
                out.append("(done)")
                continue
            lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
            lines += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows[:limit]]
            if len(rows) > limit:
                lines.append(f"(more than {limit} rows; aggregate, or raise limit)")
            out.append("\n".join(lines))
        return True, "\n\n".join(out) or "(no statement)"


def _cell(value: object) -> str:
    text = "NULL" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ")[:200]


def table_folder(cwd: Path, path: object) -> Path:
    p = Path(os.path.expanduser(str(path))) if path else cwd
    p = p if p.is_absolute() else cwd / p
    return p if p.is_dir() else cwd
