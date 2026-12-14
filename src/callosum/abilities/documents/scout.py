"""System 1 searches a folder's documents before System 2 starts, as the code scout greps the code.

    request ─words─▶ the index's BM25 (FTS5) over pages, tabs and tables, and the names of documents not read yet
      ─▶ two passages a document at most, the top 24 ─▶ System 1 judges them, 8 a state, every state at once, in a
      budget of ~1.5 s ─▶ the best pages, as `read` shows them, go into System 2's first message

The index may still be building (it starts with the request): the scout waits for it at most WAIT_S from its start,
then uses what is read so far; a document known only by its name can still be judged by it.
"""

from __future__ import annotations

import asyncio
import importlib.util
import shlex
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from callosum.abilities.look.scout import TASK_CHARS, terms
from callosum.system1.client import System1
from callosum.system1.protocol import NoulAnswer, NoulQuestion, Question
from callosum.workspace.index import Hit, Index, _name_words

WAIT_S = 1.0  # from the index's start: how long the scout waits for it before searching what is in
S1_BUDGET_S = 1.5
JUDGED = 24
PER_STATE = 8
PER_FILE = 2
CARD_CHARS = 1800
BUDGET_CHARS = 10_000
MAX_SHOWN = 6

QUESTION = (
    "Does the passage shown as [{id}] hold what the request needs: the answer, or the facts, figures, clauses or "
    "records it asks about, or the file it would change? A document not read yet is shown by its name, and its "
    "first page once that is read: judge it by those."
)


@dataclass
class Passage:
    hit: Hit
    title: str
    lexical: float
    p: float | None = None

    @property
    def score(self) -> float:
        return self.p if self.p is not None else self.lexical

    def where(self, prefix: str = "") -> str:
        path = prefix + self.hit.path
        if self.hit.page:
            return f"{path} {self.title}"
        return f"{path} (first page only: not read whole yet)" if self.hit.body else f"{path} (not read yet)"


@dataclass
class DocScouted:
    shown: list[Passage] = field(default_factory=list)
    also: list[Passage] = field(default_factory=list)
    judged: int = 0
    read: int = 0
    listed: int = 0
    done: bool = False
    failed: int = 0
    limits: str = ""
    glimpsed: bool = False
    words: list[str] = field(default_factory=list)
    waited: float = 0.0
    seconds: float = 0.0
    s1_seconds: float = 0.0
    s1_failed: bool = False

    def digest(self, prefix: str = "", again: str = "") -> str:
        """What System 2 reads before it starts (or, `again`, when System 1 searched once more as the index grew);
        `prefix` leads each path when the folder is not the working one."""
        if not self.listed and not self.limits:
            return ""
        state = f"{self.read} of {self.listed} read whole{self.limits}"
        if not self.done:
            if self.glimpsed:
                state += ", first-page pass complete"
            state += ". Indexing continues in the background. More matches may appear."
        if self.limits:
            state += ". The index is incomplete. Do not infer absence from these results."
        tools = (
            '`read` shows any document by page (pages="3-5"; tab= for a workbook), `sql` queries every spreadsheet '
            "tab, CSV and Parquet file as a table, and the text of each document read so far is in "
            f"{prefix}.callosum_workspace/text/<path>.txt (page-marked) for rg: grep cannot read a PDF or a workbook."
        )
        if importlib.util.find_spec("openpyxl"):  # the system's python often has no openpyxl: workbooks got unzipped
            tools += f" To change a workbook, use openpyxl with {shlex.quote(sys.executable)}, which has it."
        if not self.shown:
            return (
                f"[callosum] The folder's documents are indexed ({state}); System 1 found nothing in them for the "
                f"request's words ({', '.join(self.words[:12])}). {tools}"
            )
        lead = f"searched the documents again, now that {again}" if again else "searched the documents first"
        parts = [
            f"[callosum · System 1 {lead}] The folder's documents are indexed ({state}). "
            f"System 1 searched them for the request's words ({', '.join(self.words[:12])}) and judged "
            f"{self.judged} passages in {self.seconds:.1f}s. The passages most likely needed, best first:"
        ]
        for c in self.shown:
            if c.hit.body:
                parts.append(f"{c.where(prefix)} (System 1: {c.score:.2f})\n{c.hit.body.strip()}")
            else:
                parts.append(f"{c.where(prefix)} (System 1: {c.score:.2f}): read it with the read tool")
        if self.also:
            parts.append("Also possibly needed: " + "; ".join(f"{c.where(prefix)} ({c.score:.2f})" for c in self.also))
        parts.append(f"These are already read for you: start from them. {tools}")
        return "\n\n".join(parts)


async def scout_documents(
    root: Path,
    task: str,
    s1: System1 | None,
    index_started: float | None = None,
    wait_s: float = WAIT_S,
    s1_budget_s: float = S1_BUDGET_S,
) -> DocScouted:
    started = time.monotonic()
    result = DocScouted()
    index = Index(root)
    while index_started is not None and time.monotonic() - index_started < wait_s:
        if index.exists() and (await asyncio.to_thread(index.progress))[2]:
            break
        await asyncio.sleep(0.05)
    result.waited = time.monotonic() - started
    coverage = await asyncio.to_thread(index.coverage)
    result.read, result.listed, result.done = coverage.read, coverage.listed, coverage.done
    result.failed, result.limits = coverage.failed, coverage.limits()
    result.glimpsed = coverage.glimpsed
    ts = terms(task, root)
    result.words = [t.text for t in ts]
    hits = await asyncio.to_thread(index.search, [t.text + ("*" if t.plain else "") for t in ts], 80)
    pool: list[Passage] = []
    per: dict[str, int] = {}
    for rank, h in enumerate(hits):
        if per.get(h.path, 0) >= PER_FILE:
            continue
        per[h.path] = per.get(h.path, 0) + 1
        title = h.title.removeprefix(_name_words(h.path)).strip()
        pool.append(Passage(h, title, 0.5 * (1 - rank / max(len(hits), 1))))  # a stand-in rank, shown as such
        if len(pool) >= JUDGED:
            break
    result.judged = len(pool)
    if not pool:  # nothing to judge: the digest still says where the documents' text is
        result.seconds = time.monotonic() - started
        return result
    if s1 is not None:
        s1_started = time.monotonic()
        head = task if len(task) <= TASK_CHARS else task[:TASK_CHARS] + "\n[...]"

        async def judge(batch: list[tuple[int, Passage]]) -> None:
            cards = "\n\n".join(
                f"[{i}] {c.where()}:\n{c.hit.body[:CARD_CHARS]}" if c.hit.body else f"[{i}] {c.where()}"
                for i, c in batch
            )
            questions: dict[str, Question] = {
                str(i): NoulQuestion(instructions=QUESTION.format(id=i)) for i, _ in batch
            }
            asked = await s1.ask(f"Request:\n{head}\n\nPassages from the folder's documents:\n{cards}", questions)
            for i, c in batch:
                a = asked.answers.get(str(i))
                if isinstance(a, NoulAnswer):
                    c.p = a.noul

        numbered = list(enumerate(pool))
        batches = [judge(numbered[i : i + PER_STATE]) for i in range(0, len(numbered), PER_STATE)]
        try:
            await asyncio.wait_for(asyncio.gather(*batches), s1_budget_s)
        except TimeoutError:
            pass  # what was judged in time counts; the rest keep their lexical rank
        except Exception:
            pass
        result.s1_seconds = time.monotonic() - s1_started
        result.s1_failed = all(c.p is None for c in pool)
    ranked = sorted(pool, key=lambda c: -c.score)
    best = ranked[0].score
    used = 0
    for c in ranked:
        if len(result.shown) >= MAX_SHOWN or c.score < max(0.15, best * 0.3):
            break
        size = len(c.hit.body) + 120
        if used + size > BUDGET_CHARS:
            continue
        result.shown.append(c)
        used += size
    shown = {id(c) for c in result.shown}
    result.also = [c for c in ranked if id(c) not in shown and c.score >= 0.15][:8]
    result.seconds = time.monotonic() - started
    return result
