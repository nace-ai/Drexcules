"""A folder of documents: the index, and System 1's searches of it.

In a classic loop the model opens PDFs and spreadsheets one at a time to find the page that matters. Here System 1
searches them, as a move of its own (`documents`, beside `search` for the code in `decisions.MOVES`): offered where
the folder the request is about holds documents or data files, and chosen by System 1 with the whole state in view,
not by a rule. The first time it is chosen the folder is indexed by a process of its own (`drexcules.workspace`), which
System 1 watches, and the search runs on what is read so far; as more is read, the move is offered again. What it
finds goes into System 2's next request, with how to read the rest (`read`, `sql`, `look` with `docs:`).

Until 21 Nov 2026 a rule decided instead: a working directory whose files were half documents was a folder of
documents, so its index was built at the first request and every request was searched, whatever it asked. A repository
with 1,838 eval PDFs under a git-ignored `dev/` searched arXiv papers for "which branch are you on".
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING

from drexcules.abilities import Ability
from drexcules.abilities.documents.scout import DocScouted, scout_documents
from drexcules.abilities.look.scout import terms
from drexcules.events import IndexMore, IndexWatch
from drexcules.state import ago
from drexcules.workspace.extract import DOCUMENTS, TABLE_FILES
from drexcules.workspace.extract import missing as workspace_missing
from drexcules.workspace.index import SAMPLE_FILES, needs_index, sample
from drexcules.workspace.job import IndexJob

if TYPE_CHECKING:
    from drexcules.runtime import Runtime

AGAIN = "[callosum · System 1 searched the documents again"  # how the note of a later search begins


class Documents(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.index_job: IndexJob | None = None
        self.folder: Path | None = None  # the folder the request in progress is about, where it holds documents
        self.held: dict[Path, int] = {}  # documents and data files among a folder's first names, once a session
        self.request: str | None = None  # the request the documents were searched for, while it is in progress
        self.shown: set[tuple[str, int]] = set()  # (path, page) System 2 has been shown for it
        self.fresh = ""  # more of the folder read since that search: why, while the move is offered again

    def new_request(self) -> None:
        self.folder, self.request, self.shown, self.fresh = None, None, set(), ""

    async def holds(self, folder: Path | None) -> int:
        """The documents and data files among the folder's first names (hidden, `*.noindex` and git-ignored ones
        left out): what puts `read` and `sql` among the session's tools and offers the move."""
        if folder is None:
            return 0
        if folder not in self.held:
            names = await asyncio.to_thread(sample, folder)
            self.held[folder] = sum(Path(n).suffix.lower() in DOCUMENTS | TABLE_FILES for n in names)
        return self.held[folder]

    async def aim(self, folder: Path | None) -> None:
        """A new request: the folder it is about is where the move searches, if it holds documents."""
        if folder is not None:
            self.held.pop(folder, None)  # a later request can introduce new tables
        self.folder = folder if await self.holds(folder) else None

    @property
    def offered(self) -> bool:
        """`documents` is a move System 1 may choose: once a request, and again when more is read."""
        if self.folder is None or not self.settings.workspace or workspace_missing():
            return False
        return self.request is None or bool(self.fresh)

    def now(self) -> str:
        """What NOW says where the move is offered: System 1 does not choose an option blind."""
        n = self.held.get(self.folder, 0) if self.folder is not None else 0
        where = "The working directory" if self.folder == self.cwd.resolve() else f"The folder `{self.folder}`"
        many = f"{n} or more" if n >= SAMPLE_FILES else str(n)
        line = f"\n{where} holds documents or data files (PDF, Word, spreadsheets, CSV): {many}. "
        if self.fresh:
            return line + f"System 1 searched them for this request; since then {self.fresh}."
        return line + "System 1 has not searched them for this request."

    async def run(self) -> None:
        """System 1's own step, the `documents` move: the folder indexed where it is not yet, and searched for the
        request; what it finds goes to System 2 with the next cue, and System 1 decides that cue."""
        folder, text = self.folder, self.rt.request
        if folder is None or not text:
            return
        again, self.fresh, self.request = self.fresh, "", text
        self.counts["documents"] = self.counts.get("documents", 0) + 1
        self.rt.toolbox.folder = folder
        await self.start_index(text, folder)
        job = self.index_job
        try:
            found = await asyncio.wait_for(
                scout_documents(
                    folder,
                    text,
                    self.s1,
                    job.started if job is not None and job.running else None,
                    self.settings.index_wait_s,
                ),
                self.settings.scout_timeout_s,
            )
        except Exception as e:
            self.emit({"type": "doc_scout", "again": again, "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            found = None
        if found is not None:
            self._show(found, folder, again)
        await self.rt.step(f"System 1 searched the documents{' again' if again else ''}")

    def _show(self, found: DocScouted, root: Path, again: str) -> None:
        """What a search found that System 2 has not been shown goes in with its next step."""
        found.shown = [c for c in found.shown if (c.hit.path, c.hit.page) not in self.shown]
        found.also = [c for c in found.also if (c.hit.path, c.hit.page) not in self.shown]
        prefix = "" if root == self.cwd.resolve() else f"{root}/"
        digest = "" if again and not found.shown else found.digest(prefix, again=again)
        if digest:
            self.inbox.append(digest)
            self.shown |= {(c.hit.path, c.hit.page) for c in found.shown}
            lead = f"searched the documents again ({again})" if again else "searched the documents"
            self.timeline.add(
                "note", f"System 1 {lead} and showed the agent: " + "; ".join(c.where() for c in found.shown)
            )
        self._report(found, digest, again=again)

    def indexing(self) -> IndexJob | None:
        """The index build of the folder the request in progress is about, while it runs."""
        job = self.index_job
        return job if job is not None and job.running and self.request is not None else None

    async def start_index(self, text: str, folder: Path) -> None:
        """The folder gets its index built, or brought up to date, by a process of its own that System 1 watches.
        Nothing waits for it: the search uses what is read so far."""
        if workspace_missing():
            return
        job = self.index_job
        if job is not None and job.running and job.root == folder:
            return
        if not await asyncio.to_thread(needs_index, folder):
            return
        if job is not None and job.running:
            await job.kill("the request is about another folder")
        job = IndexJob(folder, [t.text for t in terms(text)][:12])
        self.index_job = job
        await job.start(on_line=lambda line: self._on_line(job, line), on_end=self._on_end)
        self._watch_in(job, job.next_watch_s)

    def _on_line(self, job: IndexJob, line: str) -> None:
        if line.startswith("listed") and not line.endswith(" 0 to read"):
            # said once there is reading to do: a build that only finds the index up to date is not news (21 Nov
            # 2026: "indexing the documents in ..." after every message of a session)
            job.reads = True
            self.emit({"type": "index_start", "folder": str(job.root)})
        if line.startswith("glimpsed"):
            job.glimpsed = True
            self.rt.queue.put_nowait(IndexMore(job, "the first pages are available"))
        if line.startswith(("listed", "glimpsed", "done")) or time.monotonic() - getattr(job, "_shown", 0.0) > 0.5:
            job._shown = time.monotonic()  # type: ignore[attr-defined]
            self.emit({"type": "index", "line": line[:200]})

    def _on_end(self, job: IndexJob) -> None:
        line = job.lines[-1] if job.lines else ""
        if job.reads or job.killed or (job.proc is not None and job.proc.returncode):
            self.emit(
                {"type": "index_done", "seconds": round(job.elapsed, 2), "killed": job.killed, "line": line[:200]}
            )
        interrupted = job.killed or (job.proc is not None and job.proc.returncode)
        self.rt.queue.put_nowait(IndexMore(job, "the index stopped" if interrupted else "the index build finished"))

    async def more(self, job: IndexJob, why: str) -> None:
        """More of the folder is read while a request it was searched for is in progress: the move is offered again,
        and System 1 decides whether to search once more. A wait on the index ends here."""
        if job is not self.index_job or self.request is None or self.rt.phase not in ("working", "waiting"):
            return
        if not job.killed and job.reads:  # an index that read nothing has nothing new to search (21 Nov 2026, live)
            self.fresh = why
        if self.rt.phase == "waiting" and not self.rt.busy:
            await self.rt.step(f"more of the documents are read: {why}")

    def _watch_in(self, job: IndexJob, delay: float) -> None:
        def due() -> None:
            if job.running:
                self.rt.queue.put_nowait(IndexWatch(job))

        asyncio.get_running_loop().call_later(delay, due)

    async def watch(self, job: IndexJob) -> None:
        if not job.running or job is not self.index_job:
            return
        if job.last_output is None:
            seen = "It has printed nothing so far."
        else:
            tail = "\n".join(job.lines)
            seen = f"Its latest output, the last of it {ago(time.monotonic() - job.last_output)} ago:\n{tail}"
        now = (
            f"The harness has been indexing the documents in {job.root} for {ago(job.elapsed)}, in the background: "
            "it reads each PDF, Word document and spreadsheet (a scanned page through OCR, seconds a page) so the "
            f"agent can search them. Nothing waits for it. {seen}"
        )
        d = await self.rt.decide(
            "watch", ["wait", "kill"], "wait", now, moment=f"index {ago(job.elapsed)}", subject="index"
        )
        if not job.running:
            return
        if d.action == "kill":
            await job.kill("System 1 stopped it: it looked stuck")
            self.timeline.add("note", "System 1 stopped the document index: it looked stuck")
        else:
            job.next_watch_s = min(job.next_watch_s * 2, self.settings.max_watch_s)
            self._watch_in(job, job.next_watch_s)

    def _report(self, found: DocScouted, digest: str, again: str = "") -> None:
        self.emit(
            {
                "type": "doc_scout",
                "again": again,
                "seconds": round(found.seconds, 2),
                "s1_seconds": round(found.s1_seconds, 2),
                "waited": round(found.waited, 2),
                "judged": found.judged,
                "read": found.read,
                "failed": found.failed,
                "limits": found.limits,
                "listed": found.listed,
                "done": found.done,
                "s1_failed": found.s1_failed,
                "chars": len(digest),
                "shown": [
                    {"path": c.hit.path, "page": c.hit.page, "title": c.title, "p": round(c.score, 3)}
                    for c in found.shown
                ],
            }
        )
