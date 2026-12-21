"""Folders of documents and data: the index, System 1's search of it, `read` by page or tab, `sql`, and the receipt
off git."""

from __future__ import annotations

import asyncio
import io
import shlex
import sqlite3
import subprocess
import sys
from pathlib import Path

import docx
import openpyxl
import pymupdf
import pytest

from conftest import bash, say
from drexcules.llm.messages import ToolCall, UserMessage
from drexcules.tools import Toolbox
from drexcules.workspace import index as indexing
from drexcules.workspace import job as jobs
from drexcules.workspace.extract import extract, ocr_available
from drexcules.workspace.index import HOME, Index, build, needs_index, sample
from drexcules.workspace.job import folder_for

# System 1 searches the documents first (the move is offered once a request), then, the move gone, the likeliest
# step left: before System 2's first step "done" is not offered either, and the first option stands.
SEARCH_DOCS = {"documents": 0.9, "done": 0.05}


def pdf(path: Path, pages: list[str]) -> None:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(72, 72, 520, 760), text, fontsize=11)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


def office(root: Path) -> Path:
    pdf(
        root / "policies" / "handbook.pdf",
        ["Welcome to the company.", "Parking: staff park in lot C after 6 pm.", "Badges are blue."],
    )
    d = docx.Document()
    d.add_heading("Payment terms", 1)
    d.add_paragraph("Invoices are due within 45 days of receipt.")
    (root / "contracts").mkdir(parents=True, exist_ok=True)
    d.save(root / "contracts" / "supply.docx")
    wb = openpyxl.Workbook()
    sales = wb.active
    sales.title = "Sales"
    sales.append(["Regional sales plan (USD)"])  # a title row above the header, as office sheets have
    sales.append(["Region", "Q1", "Q2"])
    sales.append(["North", 120, 130])
    sales.append(["South", 80, 95])
    costs = wb.create_sheet("Costs")
    costs.append(["Item", "Amount"])
    costs.append(["Rent", 5000])
    (root / "finance").mkdir(parents=True, exist_ok=True)
    wb.save(root / "finance" / "plan.xlsx")
    (root / "finance" / "orders.csv").write_text("order_id,customer,amount\n1,acme,10.5\n2,globex,20\n3,acme,4.5\n")
    return root


async def run(toolbox: Toolbox, name: str, arguments: dict):
    job = toolbox.start(ToolCall(id=name, name=name, arguments=arguments), None, lambda j: None)
    await job.task
    assert job.result is not None
    return job.result


def test_the_index_reads_documents_and_tables_and_rebuilds_only_what_changed(tmp_path):
    office(tmp_path)
    out = io.StringIO()
    build(tmp_path, out=out)
    assert "listed 4 documents, 4 to read" in out.getvalue()
    index = Index(tmp_path)
    hits = index.search(["parking"])
    assert (hits[0].path, hits[0].page) == ("policies/handbook.pdf", 2)
    assert index.search(["invoices"])[0].path == "contracts/supply.docx"
    assert {"finance__plan__sales", "finance__plan__costs", "finance__orders"} <= {t.name for t in index.tables()}
    assert "lot C" in (tmp_path / HOME / "text" / "policies" / "handbook.pdf.txt").read_text()  # for rg

    out = io.StringIO()
    build(tmp_path, out=out)
    assert "listed 4 documents, 0 to read" in out.getvalue()
    (tmp_path / "finance" / "orders.csv").write_text("order_id,customer,amount\n1,initech,7\n")
    (tmp_path / "contracts" / "supply.docx").unlink()
    out = io.StringIO()
    build(tmp_path, out=out)
    assert "listed 3 documents, 1 to read" in out.getvalue()
    assert not index.search(["invoices"]) and index.search(["initech"])


def test_a_document_the_reader_crashed_on_is_not_read_again(tmp_path):
    office(tmp_path)
    build(tmp_path, out=io.StringIO())
    with sqlite3.connect(tmp_path / HOME / "index.sqlite") as con:  # as a build that died inside this file leaves it
        con.execute("UPDATE files SET state='started' WHERE path='policies/handbook.pdf'")
    out = io.StringIO()
    build(tmp_path, out=out)
    assert "0 to read" in out.getvalue()
    with sqlite3.connect(tmp_path / HOME / "index.sqlite") as con:
        state, note = con.execute("SELECT state, note FROM files WHERE path='policies/handbook.pdf'").fetchone()
    assert state == "failed" and "crashed" in note


def test_only_a_folder_with_documents_needs_an_index(tmp_path):
    (tmp_path / "app.py").write_text("print('hi')\n")
    (tmp_path / "notes.md").write_text("# notes\n")
    assert not needs_index(tmp_path)
    office(tmp_path)
    assert needs_index(tmp_path)


def test_the_folder_a_request_names_is_the_one_indexed_never_a_home_folder(tmp_path, monkeypatch):
    cwd, other = tmp_path / "work", tmp_path / "elsewhere" / "taxes"
    cwd.mkdir()
    other.mkdir(parents=True)
    assert folder_for(f"sum up the receipts in {other}/", cwd) == other.resolve()
    assert folder_for("what does the budget say?", cwd) == cwd.resolve()
    monkeypatch.setenv("HOME", str(tmp_path))
    assert folder_for("what does the budget say?", tmp_path) is None  # run from the home folder: not all of it
    assert folder_for("look through ~/ for it", cwd) == cwd.resolve()
    # Markdown's strikethrough is no user's home folder: the request is read, where Path.expanduser raised and the
    # session ended before its first step (a SWE-bench issue with "~~There ...~~" in it, 18 Nov 2026)
    assert folder_for("the poly prints as zero ~~There is a fix~~ and `~nobody/x` too", cwd) == cwd.resolve()
    assert (
        folder_for(f"sum up {str(other.resolve()).lstrip('/')}/ ?", cwd) == other.resolve()
    )  # its first slash left off


async def test_read_shows_a_document_by_page_or_tab(tmp_path):
    toolbox = Toolbox(office(tmp_path))
    page = await run(toolbox, "read", {"path": "policies/handbook.pdf", "pages": "2"})
    assert page.status == "ok" and "lot C" in page.content and "Badges" not in page.content
    tab = await run(toolbox, "read", {"path": "finance/plan.xlsx", "tab": "costs"})
    assert "Rent" in tab.content and "North" not in tab.content
    whole = await run(toolbox, "read", {"path": "contracts/supply.docx"})
    assert "45 days" in whole.content


async def test_sql_queries_spreadsheet_tabs_and_csv_files_and_writes_nothing(tmp_path):
    toolbox = Toolbox(office(tmp_path))
    total = await run(toolbox, "sql", {"query": "SELECT sum(amount) AS s FROM finance__orders WHERE customer='acme'"})
    assert total.status == "ok" and "15.0" in total.content
    north = await run(toolbox, "sql", {"query": 'SELECT "Q2" FROM finance__plan__sales WHERE "Region"=\'North\''})
    assert "130" in north.content  # the header found below the sheet's title row
    write = await run(toolbox, "sql", {"query": "COPY (SELECT 1) TO 'out.csv'"})
    assert write.status == "error" and not (tmp_path / "out.csv").exists()


@pytest.mark.skipif(not ocr_available(), reason="needs drexcules[ocr]")
def test_a_scanned_page_is_read_through_ocr(tmp_path):
    pdf(tmp_path / "typed.pdf", ["The stipend is 85 dollars a month from April 1."])
    pix = pymupdf.open(tmp_path / "typed.pdf")[0].get_pixmap(dpi=150)
    scan = pymupdf.open()
    scan.new_page().insert_image(pymupdf.Rect(0, 0, 612, 792), pixmap=pix)  # an image of the page, no text layer
    scan.save(tmp_path / "scan.pdf")
    doc = extract(tmp_path / "scan.pdf", tmp_path, tmp_path / HOME)
    assert "OCR'd" in doc.note and "85 dollars" in doc.pages[0]


async def test_system1_searches_the_documents_before_system2_starts(make_runtime, tmp_path):
    office(tmp_path)

    def rule(name, state):
        if name == "noul":  # the scout's question about one passage
            return {"yes": 0.95 if "lot C" in state else 0.05}
        return {"move": SEARCH_DOCS}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("In lot C, after 6 pm."), index_wait_s=10)
    runtime.say("Where can staff park in the evening?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = " ".join(m.content for m in provider.requests[0][0] if isinstance(m, UserMessage))
    assert "policies/handbook.pdf page 2" in first and "lot C after 6 pm" in first
    assert next(e for e in events if e["type"] == "doc_scout")["shown"][0]["page"] == 2


async def test_system1_watches_the_index_and_stops_one_that_hangs(make_runtime, tmp_path, monkeypatch):
    office(tmp_path)
    monkeypatch.setattr(jobs.IndexJob, "argv", lambda self: ["bash", "-c", "echo 'listed 4 documents'; sleep 30"])
    monkeypatch.setattr(jobs.IndexJob, "__init__", _quick_watch(jobs.IndexJob.__init__))

    def rule(name, state):
        if name == "watch":
            return {"kill": 0.9} if "indexing the documents" in state else {"wait": 0.9}
        return {"move": SEARCH_DOCS}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("Nothing indexed yet."), index_wait_s=0.1)
    runtime.say("Where can staff park?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert provider.requests  # System 2 did not wait for the index
    for _ in range(100):
        if not runtime.documents.index_job.running:
            break
        await asyncio.sleep(0.05)
    assert runtime.documents.index_job.killed.startswith("System 1 stopped it")
    kinds = [e["type"] for e in events]
    assert kinds.index("s2_start") < kinds.index("index_done")


def test_in_a_big_folder_a_paper_is_found_by_its_first_page_before_any_is_read_whole(tmp_path, monkeypatch):
    """867 papers took 213 s to read whole: their first pages, 9 s. A search finds a paper by its title and abstract
    from then on, not when the reader reaches it."""
    pdf(tmp_path / "2601.00001v1.pdf", ["Liquid networks refine battery capacity fade.", "Experiments."])
    pdf(tmp_path / "2601.00002v1.pdf", ["Transformers learn graph traversal.", "Proofs."])
    monkeypatch.setattr(indexing, "GLIMPSE_OVER", 1)
    seen: list[list[tuple[str, int]]] = []
    real = indexing.extract

    def reading(path, root, home):
        seen.append([(h.path, h.page) for h in Index(root).search(["battery"])])
        return real(path, root, home)

    monkeypatch.setattr(indexing, "extract", reading)
    build(tmp_path, out=io.StringIO())
    assert seen[0] == [("2601.00001v1.pdf", 0)]  # before the first document is read whole
    assert Index(tmp_path).search(["battery"])[0].page == 1  # read whole, its pages replace the first-page glimpse


async def test_system1_waits_for_a_big_folders_first_pages_and_shows_system2_what_it_finds(
    make_runtime, tmp_path, monkeypatch
):
    """Cold, System 2 searched the few papers read so far, found nothing and gave up, 10 of 16 times: System 1 waits
    the seconds the first pages take, searches again, and does not end the work past what it found."""
    pdf(tmp_path / "2601.00001v1.pdf", ["Liquid networks refine battery capacity fade.", "Experiments."])
    pdf(tmp_path / "2601.00002v1.pdf", ["Transformers learn graph traversal.", "Proofs."])
    slow_read = (  # the first pages a second in (after System 2's first answer), then a whole-document read that hangs
        "import sys, time; from pathlib import Path; import drexcules.workspace.index as ix; ix.GLIMPSE_OVER = 1; "
        "ix.extract = lambda *a: time.sleep(60); time.sleep(1); ix.build(Path(sys.argv[1]))"
    )
    monkeypatch.setattr(jobs.IndexJob, "argv", lambda self: [sys.executable, "-c", slow_read, str(self.root)])

    def rule(name, state):
        if name == "noul":
            return {"yes": 0.95 if "battery" in state else 0.05}
        if name != "move":
            return {"wait": 0.9} if name == "watch" else {"routine": 1.0}
        if "has not searched them" in state or "since then the first page" in state:
            return {"documents": 1.0}  # the move, offered again once the first pages are read
        if "Steps since the user's latest message: 0" in state:
            return {"run": 1.0}
        if "searched the documents again" in state:
            return {"done": 0.6, "run": 0.4}
        return {"wait": 0.8, "done": 0.15, "run": 0.05}

    answers = iter([say("Only a few papers are read so far, and none is about that."), say("It is 2601.00001v1.pdf.")])
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(answers), index_wait_s=0, scout_timeout_s=5)
    runtime.say("Which paper models battery capacity fade?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    messages, choice = provider.requests[1]
    seen = " ".join(m.content for m in messages if isinstance(m, UserMessage))
    assert "searched the documents again" in seen and "Liquid networks refine battery" in seen
    assert choice == "auto"  # a step of work with its tools, not a final answer
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "It is 2601.00001v1.pdf."


def _quick_watch(init):
    def quick(self, *a, **k):
        init(self, *a, **k)
        self.next_watch_s = 0.3

    return quick


async def test_the_receipt_off_git_names_what_a_command_changed_and_moved(make_runtime, tmp_path):
    (tmp_path / "a.txt").write_text("a\n")
    (tmp_path / "notes.md").write_text("# notes\n")
    (tmp_path / "done").mkdir()
    steps = iter([bash("mv a.txt done/a.txt && echo more >> notes.md && echo moved")])

    def rule(name, state):
        return {"move": {"done": 0.9} if "moved" in state else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(
            name, {"routine": 1.0}
        )

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("file a.txt under done/ and note it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    final = [e for e in events if e["type"] == "agent"][-1]
    assert final.get("receipt"), final
    assert "`done/a.txt` (moved from a.txt)" in final["text"] and "`notes.md` (M)" in final["text"]


async def test_system2_can_ask_system1_for_other_matches_even_when_the_first_search_finds_nothing(
    make_runtime, tmp_path
):
    office(tmp_path)
    runtime, provider, _, _ = make_runtime(
        lambda name, state: {"move": SEARCH_DOCS}.get(name, {"routine": 1.0}),
        lambda m, c: say("No."),
        index_wait_s=10,
    )
    runtime.say("Is there anything about quarterly zeppelin maintenance?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = " ".join(m.content for m in provider.requests[0][0] if isinstance(m, UserMessage))
    assert "docs: search terms" in first and "grep" not in first


async def test_system2_is_told_a_python_that_can_edit_a_workbook(make_runtime, tmp_path):
    office(tmp_path)
    runtime, provider, _, _ = make_runtime(
        lambda name, state: {"move": SEARCH_DOCS}.get(name, {"routine": 1.0}),
        lambda m, c: say("Done."),
        index_wait_s=10,
    )
    runtime.say("Set the Q4 rent in the budget workbook to 46,000.")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = " ".join(m.content for m in provider.requests[0][0] if isinstance(m, UserMessage))
    assert "use edit with path, tab, old_text and new_text" in first
    python = shlex.split(first.split("use openpyxl with ", 1)[1].split(", which has it")[0])[0]
    check = await asyncio.create_subprocess_exec(python, "-c", "import openpyxl")
    assert await check.wait() == 0


async def test_the_documents_are_searched_only_when_system1_chooses_the_move(make_runtime, tmp_path):
    """Searching the documents is a move among the others, not a rule: offered where the folder holds documents, with
    NOW saying so, and taken where System 1 judges the request needs them. A bug report leaves them alone (no index,
    no search); a question about them gets both, in the same folder and session."""
    office(tmp_path)
    for i in range(12):
        (tmp_path / f"module_{i}.py").write_text("x = 1\n")

    def rule(name, state):
        if name != "move":
            return {"routine": 1.0, "yes": 0.0}
        if "handbook say" in state and "has not searched them" in state:
            return {"documents": 0.9, "answer": 0.1}
        return {"answer": 0.6, "documents": 0.05, "done": 0.9}

    runtime, _, s1, events = make_runtime(rule, lambda m, c: say("Fixed."), index_wait_s=10)
    runtime.say("module_3.py raises on import, fix it")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    options = [o for kind, o in s1.options if kind == "move"]
    states = [s for kind, s in s1.asked if kind == "move"]
    assert "documents" in options[0] and "holds documents or data files" in states[0]
    assert not [e for e in events if e["type"] in ("index_start", "doc_scout")]
    assert {"read", "sql"} <= {spec.name for spec in runtime.specs}  # in the tools from the start: the cache holds
    runtime.say("What does the handbook say about parking?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    assert [e for e in events if e["type"] == "index_start"] and [e for e in events if e["type"] == "doc_scout"]
    await asyncio.wait_for(runtime.documents.index_job.task, 15)
    runtime.say("What does the handbook say about lunch?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    await asyncio.wait_for(runtime.documents.index_job.task, 15)
    # searched again, and the index brought up to date with nothing to read: no word of an index being built
    assert len([e for e in events if e["type"] == "doc_scout"]) == 2
    assert len([e for e in events if e["type"] == "index_start"]) == 1
    # nor is the move offered again for it, were the request still in progress
    runtime.documents.request, runtime.phase = "lunch", "working"
    await runtime.documents.more(runtime.documents.index_job, "every document is read")
    assert not runtime.documents.fresh


def test_git_ignored_and_noindex_folders_are_not_the_folders_documents(tmp_path):
    """A repository's eval fixtures (git-ignored, or in a `*.noindex` folder) are no documents of its own: they made
    every request of a session in it search arXiv papers. A folder the user names is searched though git ignores it."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("dev/\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    pdf(tmp_path / "dev" / "evals" / "paper.pdf", ["An eval paper."])
    pdf(tmp_path / "papers.noindex" / "copy.pdf", ["A copy."])
    assert sample(tmp_path) == ["app.py"] and not needs_index(tmp_path)
    assert needs_index(tmp_path / "dev" / "evals")


async def test_partial_folder_coverage_does_not_claim_unread_documents(tmp_path, monkeypatch):
    from drexcules.abilities.documents.scout import scout_documents as scout

    (tmp_path / "empty.pdf").touch()
    (tmp_path / "working.csv").write_text("item,count\nspanner,2\n")
    (tmp_path / "oversize.pdf").write_bytes(b"0" * 200)
    monkeypatch.setattr(indexing, "MAX_FILE_BYTES", 100)
    report = io.StringIO()
    build(tmp_path, out=report)
    assert Index(tmp_path).progress() == (1, 2, True)
    assert "1 indexed" in report.getvalue() and "1 failed" in report.getvalue() and "1 oversized" in report.getvalue()
    found = await scout(tmp_path, "find spanners", None)
    assert found.failed == 1 and found.read == 1
    assert "1 failed" in found.digest() and "1 oversized" in found.digest() and "all 2 read" not in found.digest()
    (tmp_path / "third.csv").write_text("item,count\nbolt,3\n")
    monkeypatch.setattr(indexing, "MAX_DOCUMENTS", 2)
    build(tmp_path, out=io.StringIO())
    assert "file limit" in (await scout(tmp_path, "find spanners", None)).digest()


def test_search_and_sql_do_not_use_stale_or_redirected_content(tmp_path):
    folder = tmp_path / "Project ? #"
    folder.mkdir()
    source = folder / "tools.csv"
    source.write_text("item,count\nspanner,2\n")
    build(folder, out=io.StringIO())
    index = Index(folder)
    assert index.search(["spanner"]) and index.tables()
    source.write_text("item,count\nwrench,25\n")
    assert not index.search(["spanner"]) and not index.tables() and not index.entry(source.name)
    build(folder, out=io.StringIO())
    assert index.search(["wrench"])
    source.rename(tmp_path / "outside.csv")
    source.symlink_to(tmp_path / "outside.csv")
    assert not index.search(["wrench"]) and not index.tables() and not index.entry(source.name)


@pytest.mark.parametrize("initial", [b"", b"incomplete index"])
def test_unavailable_index_is_a_cache_miss_for_all_readers(tmp_path, initial):
    folder = tmp_path / HOME
    folder.mkdir()
    (folder / "index.sqlite").write_bytes(initial)
    index = Index(tmp_path)
    assert index.progress() == (0, 0, False)
    assert not index.entry("terms.pdf") and not index.tables() and not index.search(["terms"])
    # Opening a document before startup has finished falls back to its original contents.
    pdf(tmp_path / "terms.pdf", ["Lookup while the index starts"])
    from drexcules.workspace.tools import read_document

    ok, body = read_document(tmp_path / "terms.pdf", tmp_path)
    assert ok and "Lookup while the index starts" in body


def test_partial_pages_or_invalid_titles_force_reextraction(tmp_path):
    import contextlib

    pdf(tmp_path / "terms.pdf", ["page one", "page two"])
    build(tmp_path, out=io.StringIO())
    index = Index(tmp_path)
    assert len(index.entry("terms.pdf")["pages"]) == 2
    with contextlib.closing(sqlite3.connect(index.path)) as con:
        con.execute("UPDATE files SET titles='['")
        con.commit()
        assert index.entry("terms.pdf") is None
        con.execute("UPDATE files SET titles=?", ('["a","b"]',))
        con.execute("DELETE FROM passages WHERE page=2")
        con.commit()
    assert index.entry("terms.pdf") is None


def test_parallel_pdf_reads_match_serial_and_keep_priority_and_tables(tmp_path, monkeypatch):
    from drexcules.workspace import readers

    office(tmp_path)
    pdf(tmp_path / "later.pdf", ["Another lease expires at the end of September."])
    (tmp_path / "empty.pdf").write_bytes(b"")
    monkeypatch.setattr(indexing, "GLIMPSE_OVER", 1)
    monkeypatch.setattr(readers.os, "cpu_count", lambda: 6)

    def contents():
        out = io.StringIO()
        build(tmp_path, first=["later"], out=out)
        index = Index(tmp_path)
        assert index.progress() == (5, 6, True)
        assert index.coverage().failed == 1
        assert index.glimpsed() and "read 1/6 later.pdf" in out.getvalue()
        assert index.tables() and index.search(["parking"])[0].page == 2
        with sqlite3.connect(index.path) as con:
            return con.execute("SELECT * FROM passages ORDER BY path, page").fetchall()

    original = contents()
    with sqlite3.connect(Index(tmp_path).path) as con:
        con.execute("DELETE FROM files")
        con.execute("DELETE FROM passages")
    monkeypatch.setattr(readers, "PARALLEL_AT", 2)
    assert contents() == original
    with readers.Readers(tmp_path, ["handbook.pdf", "later.pdf"]) as pool:
        pending = list(pool.prepare(["later.pdf"], readers.first_page))
        assert pending[0][1].result().startswith("Another lease")


def test_reader_unavailable_falls_back_once_in_order(tmp_path, monkeypatch):
    from drexcules.workspace import readers

    attempts = []

    def unavailable(*a, **kw):
        attempts.append(1)
        raise PermissionError

    monkeypatch.setattr(readers, "ProcessPoolExecutor", unavailable)
    monkeypatch.setattr(readers.os, "cpu_count", lambda: 6)
    names = [f"{i}.pdf" for i in range(150)]
    with readers.Readers(tmp_path, names) as pool:
        for _ in range(2):
            assert list(pool.prepare(names, readers.first_page)) == [(rel, None) for rel in names]
    assert len(attempts) == 1


def test_resume_reuses_the_preview_row_without_duplicate_matches(tmp_path):
    path = tmp_path / "terms.pdf"
    pdf(path, ["The quick brown fox jumps over the lazy dog."])
    info = path.stat()
    con = indexing.connect(tmp_path)
    con.execute(
        "INSERT INTO files(path,size,mtime_ns,state) VALUES(?,?,?,'listed')",
        (path.name, info.st_size, info.st_mtime_ns),
    )
    con.execute("INSERT INTO passages VALUES (?,0,'terms','The quick brown fox')", (path.name,))
    con.commit()
    con.close()
    build(tmp_path, out=io.StringIO())
    assert [hit.page for hit in Index(tmp_path).search(["fox"])] == [1]


async def test_document_ranking_keeps_record_numbers_and_matches_deep_inside_long_pages(tmp_path, monkeypatch):
    from drexcules.abilities.documents import scout
    from drexcules.system1.client import System1
    from drexcules.system1.protocol import Answers, NoulAnswer
    from drexcules.workspace.extract import Doc

    for n in range(25):
        (tmp_path / f"invoice_2024_{n:03}.pdf").touch()
    line = "Perishable cargo must ship in insulated boxes."
    prefix = "Replacement clauses and legal terms for returning packages.\n" * 250

    def read(path, root, home):
        return Doc([prefix + line if "023" in path.name else "Invoice and shipping records."], ["page 1"])

    monkeypatch.setattr(indexing, "extract", read)
    build(tmp_path, out=io.StringIO())
    states = []

    class Rank:
        async def decide(self, state, questions):
            states.append(state)
            assert len(questions) == scout.JUDGED
            return Answers(answers={k: NoulAnswer(noul=0.99 if k == "0" else 0.01) for k in questions})

    result = await scout.scout_documents(tmp_path, "Which invoice 2024-023 mentions perishable cargo?", System1(Rank()))
    assert len(states) == 1 and "invoice_2024_023" in states[0] and line in states[0]
    assert prefix not in states[0]
    (passage,) = result.shown
    assert passage.hit.path == "invoice_2024_023.pdf" and line in passage.hit.body
    assert "excerpt" in passage.hit.body and not result.also
    assert len(passage.hit.body) < scout.BUDGET_CHARS
    numeric = await scout.scout_documents(tmp_path, "Find invoice_2024_023", None)
    assert numeric.shown[0].hit.path == passage.hit.path


def test_document_terms_keep_quarters_and_find_related_word_forms(tmp_path):
    from drexcules.abilities.documents.scout import query_terms

    terms = query_terms("Show quarterly expenses for Q4 and the policy for working remotely", tmp_path)
    assert "Q4" in terms and "remote*" in terms


async def test_docs_lookup_runs_inside_the_named_folder_without_a_new_model_call(make_runtime, tmp_path):
    folder = office(tmp_path / "archive")
    build(folder, out=io.StringIO())
    rt, _, _, _ = make_runtime(lambda *_: {"routine": 1}, lambda *_: say("ok"))
    assert "No document folder" in (await rt.look.asked("docs: parking"))[1]
    await rt.documents.aim(folder)
    before = rt.s1.usage.asks
    _, text = await rt.look.asked("docs: parking\ndocs: invoices")
    assert f"{folder}/policies/handbook.pdf page 2" in text and "lot C" in text
    assert "contracts/supply.docx" in text and "45 days" in text
    (folder / "policies/handbook.pdf").write_bytes(b"edited")
    assert "lot C" not in (await rt.look.asked("docs: parking"))[1]
    assert rt.s1.usage.asks == before


async def test_docs_lookup_handles_missing_or_empty_index(make_runtime, tmp_path):
    folder = office(tmp_path)
    rt, _, _, _ = make_runtime(lambda *_: {"routine": 1}, lambda *_: say("ok"))
    await rt.documents.aim(folder)
    assert "No document index" in (await rt.look.asked("docs: returns"))[1]
    assert not (folder / HOME).exists()
    build(folder, out=io.StringIO())
    assert "supply words" in (await rt.look.asked("docs:   "))[1]
    assert "No matches" in (await rt.look.asked("docs: zeppelin"))[1]


@pytest.mark.parametrize("redirect", ["", ".gitignore", "index.sqlite", "index.sqlite-wal", "index.sqlite-shm"])
def test_index_rejects_redirected_cache_files(tmp_path, redirect):
    root = tmp_path / "project"
    root.mkdir()
    home = root / HOME
    if redirect:
        home.mkdir()
        outside = tmp_path / "untouched"
        outside.write_text("private")
        (home / redirect).symlink_to(outside)
    else:
        outside = tmp_path / "folder"
        outside.mkdir()
        home.symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        build(root, out=io.StringIO())
    assert not Index(root).exists()
    if redirect:
        assert outside.read_text() == "private"
    else:
        assert list(outside.iterdir()) == []


def test_cache_never_publishes_a_partial_file_or_follows_redirects(tmp_path):
    from drexcules.workspace import cache

    home = tmp_path / HOME
    cache.publish(home, "ocr/page.json", "complete")
    target = home / "ocr" / "page.json"
    with pytest.raises(ValueError), cache.writer(home, "ocr/page.json") as out:
        out.write("partial")
        assert target.read_text() == "complete"
        raise ValueError("reader stopped")
    assert list(target.parent.iterdir()) == [target]
    with cache.writer(home, "ocr/page.json") as out:
        out.write("new")
        assert target.read_text() == "complete"
    assert target.read_text() == "new"

    outside = tmp_path / "outside"
    outside.mkdir()
    for folder in ("text", "tables"):
        (home / folder).symlink_to(outside, target_is_directory=True)
        with pytest.raises(OSError):
            cache.publish(home, f"{folder}/nested/tab.csv", "data")
    assert not list(outside.iterdir())
    with pytest.raises(OSError):
        cache.publish(home, "../outside/other", "data")
    other = tmp_path / "alias"
    other.hardlink_to(target)
    with pytest.raises(OSError):
        cache.publish(home, "ocr/page.json", "data")
    assert other.read_text() == "new"


def test_stale_record_cannot_remove_a_file_outside_the_cache(tmp_path):
    target = tmp_path / "keep.txt"
    target.write_text("safe")
    build(tmp_path, out=io.StringIO())
    with sqlite3.connect(Index(tmp_path).path) as con:
        con.execute("INSERT INTO files(path,size,mtime_ns,state) VALUES('../../keep',0,0,'indexed')")
    build(tmp_path, out=io.StringIO())
    assert target.read_text() == "safe"


def test_sql_refreshes_visible_sources_and_isolates_scratch_tables(tmp_path):
    from drexcules.workspace.tools import SqlSession

    project = tmp_path / "project"
    project.mkdir()
    first = project / "orders.csv"
    first.write_text("id,total\n1,42\n")
    other = tmp_path / "other.csv"
    other.write_text("id,total\n2,73\n")
    sql = SqlSession(project)
    ok, text = sql.run("CREATE TABLE tmp AS SELECT * FROM orders; SELECT total FROM tmp")
    assert ok and "42" in text
    assert sql.run("SELECT total FROM tmp")[0]
    assert not sql.run(f"SELECT * FROM read_csv('{other}')")[0]
    first.unlink()
    first.symlink_to(other)
    assert not sql.run("SELECT total FROM orders")[0]
    assert not sql.run(f"SELECT * FROM read_csv('{first}')")[0]
    (project / "more.csv").write_text("id,total\n5,98\n")
    assert "98" in sql.run("SELECT total FROM more")[1]


def test_sql_uses_the_named_folder_and_disambiguates_normalized_names(tmp_path, monkeypatch):
    from drexcules.workspace.tools import SqlSession

    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "a b.csv").write_text("x\n10\n")
    (folder / "a-b.csv").write_text("x\n15\n")
    (tmp_path / "a b.csv").write_text("x\n30\n")
    monkeypatch.chdir(tmp_path)
    ok, text = SqlSession(folder).run("SELECT a_b.x + a_b_2.x FROM a_b, a_b_2")
    assert ok and "25" in text


def test_workbook_queries_reconstruct_views_and_ignore_cached_sql(tmp_path):
    import json

    from drexcules.workspace.tools import SqlSession

    office(tmp_path)
    build(tmp_path, out=io.StringIO())
    rel = "finance/plan.xlsx"
    with sqlite3.connect(Index(tmp_path).path) as db:
        raw = json.loads(db.execute("SELECT tables FROM files WHERE path=?", (rel,)).fetchone()[0])
        assert "select" not in raw[0]
        raw[0]["select"] = "SELECT 9999 AS Q2"
        raw[0]["name"] = "different"
        db.execute("UPDATE files SET tables=? WHERE path=?", (json.dumps(raw), rel))
    sql = SqlSession(tmp_path)
    query = """SELECT "Q2" FROM finance__plan__sales WHERE "Region"='North'"""
    assert "130" in sql.run(query)[1]
    staged = tmp_path / HOME / "tables" / f"{rel}.1.csv"
    staged.unlink()
    assert "130" in sql.run(query)[1]
    assert staged.is_file()


async def test_parallel_sql_calls_never_consume_another_result(tmp_path):
    toolbox = Toolbox(tmp_path)
    jobs = [run(toolbox, "sql", {"query": f"SELECT {i} AS my_result"}) for i in range(8)]
    for i, result in enumerate(await asyncio.gather(*jobs)):
        assert result.status == "ok" and f"| {i} |" in result.content


def test_document_page_ranges_are_bounded_by_the_file_length():
    from drexcules.workspace.tools import _pages

    assert _pages("1-999999999999", 2) == [1, 2]
    assert _pages("9" * 5000, 1) == []


def mixed_pdf(path):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((40, 40), "Short title")
        doc.new_page()
        page = doc.new_page()
        page.insert_text((40, 40), "Annex")
        page.draw_rect(pymupdf.Rect(40, 60, 100, 100), fill=(1, 0, 0))
        doc.new_page().insert_text((40, 40), "The handbook says to use the west gate.")
        doc.save(path)


def test_ocr_failure_keeps_text_on_every_page(tmp_path, monkeypatch):
    from drexcules.workspace import extract as reader

    path = tmp_path / "guide.pdf"
    mixed_pdf(path)
    attempted = []

    def broken(self, page):
        attempted.append(page.number)
        raise ImportError("unavailable native library in a private path")

    monkeypatch.setattr(reader, "ocr_available", lambda: True)
    monkeypatch.setattr(reader.PageOcr, "_recognize", broken)
    result = reader.extract(path, tmp_path, tmp_path / HOME)
    assert attempted == [2]
    assert result.pages == ["Short title", "", "Annex", "The handbook says to use the west gate."]
    assert "OCR failed with ImportError" in result.note and "private path" not in result.note
    assert not list((tmp_path / HOME).rglob("*.json"))


def test_index_rechecks_only_skipped_scans_when_ocr_installed(tmp_path, monkeypatch):
    from drexcules.workspace import extract as reader

    mixed_pdf(tmp_path / "guide.pdf")
    pdf(tmp_path / "title.pdf", ["Summary"])
    monkeypatch.setattr(reader, "ocr_available", lambda: False)
    build(tmp_path, out=io.StringIO())
    assert "OCR unavailable" in Index(tmp_path).entry("guide.pdf")["note"]
    monkeypatch.setattr(reader, "ocr_available", lambda: True)
    assert Index(tmp_path).entry("guide.pdf") is None
    assert reader.retry_ocr("1 scanned: 1 have no text (install drexcules[ocr])")
    monkeypatch.setattr(reader.PageOcr, "_recognize", lambda self, page: [(0, 0, 40, 20, "Depot")])
    out = io.StringIO()
    build(tmp_path, out=out)
    assert "listed 2 documents, 1 to read" in out.getvalue()
    assert Index(tmp_path).search(["Depot"])[0].page == 3
    assert Index(tmp_path).entry("guide.pdf")["pages"][2] == "Depot"
    # A damaged cache record cannot block reading the rest of this file.
    cache = next((tmp_path / HOME / "ocr").rglob("3.json"))
    cache.write_text('[["incomplete"]]')
    assert extract(tmp_path / "guide.pdf", tmp_path, tmp_path / HOME).pages[2] == "Depot"
    monkeypatch.setattr(reader.PageOcr, "_recognize", lambda *_: pytest.fail("no need to re-read a cached page"))
    assert extract(tmp_path / "guide.pdf", tmp_path, tmp_path / HOME).pages[2] == "Depot"
