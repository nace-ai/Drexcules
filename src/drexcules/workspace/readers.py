"""Read several PDFs ahead in large folders. The parent alone writes the index.

PDF parsing uses native process-wide state. Isolate each reader so a malformed
document cannot take down another worker. Only one future per worker can be
outstanding, and results are consumed in the original priority order.
"""

from __future__ import annotations

import multiprocessing as mp
import os
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import ExitStack
from pathlib import Path

PARALLEL_AT = 100
MAX_WORKERS = 3


def first_page(path: Path) -> str:
    import pymupdf

    with pymupdf.open(path) as doc:
        return doc[0].get_text().strip() if doc.page_count else ""


class Readers(ExitStack):
    def __init__(self, root: Path, pdfs: list[str]) -> None:
        super().__init__()
        self.root = root
        self.disabled = False
        self.workers: list[ProcessPoolExecutor | None] = []
        if len(pdfs) < PARALLEL_AT or mp.current_process().daemon:
            return
        count = min(MAX_WORKERS, (os.cpu_count() or 1) // 2)
        if count > 1:
            self.workers = [None] * count

    def prepare[T](self, paths: list[str], read: Callable[[Path], T]) -> Iterator[tuple[str, Future[T] | None]]:
        """None: caller reads synchronously, retaining the original crash recovery marker."""
        pending: deque[tuple[str, Future[T] | None]] = deque()
        for n, rel in enumerate(paths):
            if not self.workers:
                yield rel, None
                continue
            slot = n % len(self.workers)
            if len(pending) == len(self.workers):
                yield pending.popleft()
            future = None
            if not self.disabled and rel.lower().endswith(".pdf"):
                try:
                    worker = self.workers[slot]
                    if worker is None:
                        worker = self.enter_context(ProcessPoolExecutor(1, mp_context=mp.get_context("spawn")))
                        self.workers[slot] = worker
                    future = worker.submit(read, self.root / rel)
                except BrokenProcessPool:
                    # Only this worker died. Its previous document has a failed future.
                    self.workers[slot] = None
                except (OSError, RuntimeError, ImportError):
                    # Process creation may be unavailable. Finish pending reads in order
                    # and stay serial for the rest of this build, including the second pass.
                    self.disabled = True
            pending.append((rel, future))
        yield from pending
