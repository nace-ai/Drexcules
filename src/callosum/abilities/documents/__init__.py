"""A folder of documents: the index, and System 1's searches of it.

In a classic loop the model opens PDFs and spreadsheets one at a time to find the page that matters. Here a folder of
documents is indexed in the background by a process of its own (`callosum.workspace`), which System 1 watches, and
System 1 searches what is indexed: before System 2's first step, and again as more of the folder is read. What it
finds goes into System 2's next request.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import TYPE_CHECKING

from callosum.abilities import Ability
from callosum.abilities.documents.scout import DocScouted, scout_documents
from callosum.abilities.look.scout import terms
from callosum.decisions import DOCUMENTS_WANTED, Decision
from callosum.events import IndexMore, IndexWatch
from callosum.state import ago
from callosum.system1.protocol import NoulAnswer, NoulQuestion
from callosum.workspace.extract import DOCUMENTS, TABLE_FILES
from callosum.workspace.extract import missing as workspace_missing
from callosum.workspace.index import needs_index, sample
from callosum.workspace.job import IndexJob

if TYPE_CHECKING:
    from callosum.runtime import Runtime

DOCUMENT_SHARE = 0.5  # of a folder's files: from here it is a folder of documents, and no ask is needed
AGAIN = "[callosum · System 1 searched the documents again"  # how the note of a later search begins


class Documents(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.index_job: IndexJob | None = None
        self.request: str | None = None  # the request the document scout searched for, while it is in progress
        self.shown: set[tuple[str, int]] = set()  # (path, page) System 2 has been shown for it

    def search(self, text: str, named: Path | None = None) -> asyncio.Future | None:
        """Start System 1's search of the indexed documents for a new request; None where there is no index for the
        folder, or the request names another folder. It runs beside the code scout: `found` takes what it brings."""
        job = self.index_job
        if not self.settings.workspace or job is None or job.root != self.rt.toolbox.folder:
            return None
        if named is not None and not named.is_relative_to(job.root):
            return None  # a question about nace/intern/ is not one for the documents of ~/test, indexed for the last
        return asyncio.ensure_future(
            asyncio.wait_for(
                scout_documents(
                    job.root, text, self.s1, job.started if job.running else None, self.settings.index_wait_s
                ),
                self.settings.scout_timeout_s,
            )
        )

    async def found(self, text: str, pending: asyncio.Future | None) -> None:
        """What the search started by `search` found goes to System 2, and the request is kept for later searches."""
        self.request, self.shown = (text if pending is not None else None), set()
        if pending is not None and self.index_job is not None:
            await self.scouted(pending, self.index_job.root)

    def indexing(self) -> IndexJob | None:
        """The index build of the folder the request in progress is about, while it runs."""
        job = self.index_job
        return job if job is not None and job.running and self.request is not None else None

    async def wanted(self, text: str, folder: Path) -> bool:
        """Whether the request is about the folder's documents and tables. A folder that is mostly documents: yes. One
        of code that holds a few, or a folder the request only names (a path in a pasted traceback): System 1 reads
        the request. Without this a bug report that named /tmp had 2,775 of its documents indexed, and a third of
        the SWE-bench repositories (a few PDFs among the code) had an index built that no step used."""
        names = await asyncio.to_thread(sample, folder)
        held = [n for n in names if Path(n).suffix.lower() in DOCUMENTS | TABLE_FILES]
        if not held:
            return False
        if folder == self.cwd.resolve() and len(held) >= DOCUMENT_SHARE * len(names):
            return True
        state = (
            f"Request:\n{text[:2500]}\n\nThe folder `{folder}` holds {len(names)} files or more; {len(held)} of "
            f"them are documents or data files, such as: {', '.join(held[:8])}."
        )
        asked = await self.s1.ask(state, {"documents": NoulQuestion(instructions=DOCUMENTS_WANTED)})
        answer = asked.answers.get("documents")
        p = answer.noul if isinstance(answer, NoulAnswer) else None
        wanted = p is None or p >= 0.5  # System 1 out of reach: as before, a folder with documents gets its index
        self.emit(
            Decision(
                "documents",
                "the user has just written",
                "index" if wanted else "leave",
                probabilities={"wanted": p, "not": 1 - p} if p is not None else {},
                latency_ms=round(asked.latency_ms),
                fallback=p is None,
            ).event()
        )
        return wanted

    async def start_index(self, text: str, folder: Path) -> None:
        """A folder of documents gets its index built, or brought up to date, by a process of its own that System 1
        watches. Nothing waits for it: System 2 starts at once, and the scout searches what is read so far."""
        if workspace_missing():
            return
        self.rt.toolbox.folder = folder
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
        self.emit({"type": "index_start", "folder": str(folder)})
        self._watch_in(job, job.next_watch_s)

    def _on_line(self, job: IndexJob, line: str) -> None:
        if line.startswith("glimpsed"):
            job.glimpsed = True
            self.rt.queue.put_nowait(IndexMore(job, "the first page of every PDF is read"))
        if line.startswith(("listed", "glimpsed", "done")) or time.monotonic() - getattr(job, "_shown", 0.0) > 0.5:
            job._shown = time.monotonic()  # type: ignore[attr-defined]
            self.emit({"type": "index", "line": line[:200]})

    def _on_end(self, job: IndexJob) -> None:
        line = job.lines[-1] if job.lines else ""
        self.emit({"type": "index_done", "seconds": round(job.elapsed, 2), "killed": job.killed, "line": line[:200]})
        self.rt.queue.put_nowait(IndexMore(job, "the index stopped" if job.killed else "every document is read"))

    async def more(self, job: IndexJob, why: str) -> None:
        """More of the folder is read while a request about it is in progress: System 1 searches again, and what it
        finds that System 2 has not been shown goes in with System 2's next step. A wait on the index ends here."""
        if job is not self.index_job or self.request is None or self.rt.phase not in ("working", "waiting"):
            return
        new = []
        if not job.killed:
            try:
                found = await asyncio.wait_for(
                    scout_documents(job.root, self.request, self.s1), self.settings.scout_timeout_s
                )
            except Exception as e:
                self.emit({"type": "doc_scout", "again": why, "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            else:
                new = found.shown = [c for c in found.shown if (c.hit.path, c.hit.page) not in self.shown]
                found.also = [c for c in found.also if (c.hit.path, c.hit.page) not in self.shown]
                digest = ""
                if new:
                    self.shown |= {(c.hit.path, c.hit.page) for c in new}
                    prefix = "" if job.root == self.cwd.resolve() else f"{job.root}/"
                    digest = found.digest(prefix, again=why)
                    self.inbox.append(digest)
                    self.timeline.add(
                        "note",
                        f"System 1 searched the documents again ({why}) and showed the agent: "
                        + "; ".join(c.where() for c in new),
                    )
                self._report(found, digest, again=why)
        if self.rt.phase == "waiting" and not self.rt.busy:
            found_what = f"{len(new)} passages the agent has not seen" if new else "nothing new"
            await self.rt.step(f"System 1 searched the documents again, now that {why}, and found {found_what}")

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

    async def scouted(self, pending: asyncio.Future, root: Path) -> None:
        try:
            found = await pending
        except Exception as e:
            self.emit({"type": "doc_scout", "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            return
        prefix = "" if root == self.cwd.resolve() else f"{root}/"
        if digest := found.digest(prefix):
            self.inbox.insert(0 if not self.inbox else 1, digest)  # after the request, before the code
            self.shown |= {(c.hit.path, c.hit.page) for c in found.shown}
            self.timeline.add(
                "note",
                "System 1 searched the documents first and showed the agent: "
                + "; ".join(c.where() for c in found.shown),
            )
        self._report(found, digest)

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
