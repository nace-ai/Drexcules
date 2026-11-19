"""`read` for documents (by page or tab) and `sql` over a folder's tables. Both work on any document whether the
index has read it yet or not: what the index holds saves the extraction, nothing more. Statement checks after
nace-harness's `sql` tool (`intern/extensions/workspace/tools.py`, Apache-2.0)."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from callosum.workspace.extract import (
    DOCUMENTS,
    INSTALL,
    TABLE_FILES,
    WORKBOOKS,
    Doc,
    Table,
    connect,
    extract,
    missing,
    table_file,
)
from callosum.workspace.index import HOME, Index, find_home, walk

READ_CHARS = 16_000  # pages a `read` without pages= shows at most
SQL_ROWS = 50
TABLE_SCAN_FILES = 5000
ALLOWED = frozenset({"SELECT", "EXPLAIN", "CREATE", "DROP", "INSERT", "UPDATE", "DELETE"})  # the in-memory db only
_SECRET = re.compile(r"^\s*create\s+(?:or\s+replace\s+)?(?:persistent\s+|temporary\s+|temp\s+)?secret\b", re.I)
_RANGE = re.compile(r"^\s*(\d+)\s*(?:-\s*(\d+))?\s*$")
_CACHE: dict[tuple[str, int, int], Doc] = {}


def is_document(path: Path) -> bool:
    return path.suffix.lower() in DOCUMENTS


def _doc(path: Path, cwd: Path) -> tuple[Doc, str]:
    """The document's pages: from the index when it has read the file as it is now, else extracted here."""
    root = find_home(path.parent) or (cwd if path.is_relative_to(cwd) else path.parent)
    rel = path.relative_to(root).as_posix()
    if entry := Index(root).entry(rel):
        return Doc(entry["pages"], entry["titles"], entry["tables"], entry["note"]), "index"
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key not in _CACHE:
        _CACHE[key] = extract(path, root, root / HOME)
    return _CACHE[key], "read now"


def _pages(spec: str, count: int) -> list[int]:
    out: list[int] = []
    for part in str(spec).split(","):
        if m := _RANGE.match(part):
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            out.extend(n for n in range(a, b + 1) if 1 <= n <= count)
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


class SqlSession:
    """One in-memory DuckDB a session keeps: a view for every table under the folder (CSV, TSV and Parquet files
    read in place, workbook tabs staged as CSV), refreshed before each query; what a query creates stays for the
    next ones."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.con: Any = None
        self.views: dict[str, str] = {}  # name -> select

    def _tables(self) -> list[Table]:
        index = Index(self.root)
        known = {t.source.split("#")[0]: t for t in index.tables()}
        tables: list[Table] = []
        for n, (rel, _st) in enumerate(walk(self.root)):
            if n >= TABLE_SCAN_FILES:
                break
            suffix = Path(rel).suffix.lower()
            if suffix not in TABLE_FILES | WORKBOOKS:
                continue
            if suffix in WORKBOOKS:
                if rel in known and index.entry(rel):
                    tables += [t for t in index.tables() if t.source.split("#")[0] == rel]
                else:
                    doc, _ = _doc(self.root / rel, self.root)
                    tables += doc.tables
            elif rel in known:
                tables.append(known[rel])
            else:
                try:
                    tables += table_file(self.root / rel, self.root).tables
                except Exception:  # an unreadable file is left out, not the query
                    continue
        return tables

    def run(self, query: str, limit: int = SQL_ROWS) -> tuple[bool, str]:
        if need := missing():
            return False, f"sql needs {', '.join(need)}: {INSTALL}"
        import duckdb

        if self.con is None:
            self.con = connect(self.root)
        for t in self._tables():
            if self.views.get(t.name) != t.select:
                self.con.execute(f'CREATE OR REPLACE VIEW "{t.name}" AS {t.select}')
                self.views[t.name] = t.select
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
