"""System 1 searches a folder's documents before System 2 starts, as the code scout greps the code.

    request ─words─▶ the index's BM25 (FTS5) over pages, tabs and tables, and the names of documents not read yet
      ─▶ two passages a document at most, the top 12 ─▶ System 1 judges short match windows together, in a
      budget of ~1.5 s ─▶ the best pages, as `read` shows them, go into System 2's first message

The index may still be building (it starts with the request): the scout waits for it at most WAIT_S from its start,
then uses what is read so far; a document known only by its name can still be judged by it.
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
import shlex
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from drexcules.abilities.look.scout import TASK_CHARS, terms
from drexcules.system1.client import System1
from drexcules.system1.protocol import NoulAnswer, NoulQuestion, Question
from drexcules.workspace.index import Hit, Index, _name_words

WAIT_S = 1.0  # from the index's start: how long the scout waits for it before searching what is in
S1_BUDGET_S = 1.5
JUDGED = 12
PER_FILE = 2
CARD_CHARS = 640
BUDGET_CHARS = 10_000
MAX_SHOWN = 6

QUESTION = (
    "Does [{id}] contain the requested facts or records, or identify the file to change? "
    "Judge previews by their names and available text."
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

    def preview(self) -> str:
        body = self.hit.body.strip()
        if len(body) <= CARD_CHARS:
            return body
        start = " ".join(body[:150].split())
        found = " ".join(self.hit.snippet.split())
        if not found or found.startswith(start):
            return body[:CARD_CHARS]
        return f"{start} …\n{found}"[:CARD_CHARS]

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
    workbook: bool = False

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
            "For more matches, use `look` with `docs: search terms` to search indexed pages. "
            'Use `read` with pages="3-5" or tab= for complete pages or tabs, and `sql` for spreadsheet tabs, '
            "CSV and Parquet tables."
        )
        if self.workbook:
            tools += (
                " For .xlsx value changes, use edit with path, tab, old_text and new_text. "
                "Use row_label and column_label from the table, not a guessed address. Each edit verifies the value. "
                "Leave other cells alone unless requested."
            )
            if importlib.util.find_spec("openpyxl"):
                tools += f" For structural changes or unsupported cells, use openpyxl with {shlex.quote(sys.executable)}, which has it."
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


def query_terms(task: str, root: Path) -> list[str]:
    """Keep numbers in dates and identifiers. Code search intentionally drops plain digits."""
    words = []
    for term in terms(task, root):
        word = term.text
        if term.plain and word.endswith("ly") and len(word) >= 7:
            word = word[:-2]
        words.append(word + ("*" if term.plain else ""))
    words += re.findall(r"(?<![A-Za-z0-9])[a-zA-Z]*\d[\da-zA-Z]*", task.replace(str(root), " "))
    return list(dict.fromkeys(words))[:32]


def lookup(folder: Path, query: str, prefix: str) -> str:
    """Look up further terms in the selected folder. No new index, generated command or model request."""
    index = Index(folder)
    if not index.exists():
        return "No document index is available yet. Use read for a known document."
    # Literal tokens only. Keep reference numbers and non-English words.
    words = list(dict.fromkeys(re.findall(r"[^\W_]{2,}", query)))[:32]
    if not words:
        return "After docs: supply words or identifiers of at least two characters."
    coverage = index.coverage()
    state = f"{coverage.read} of {coverage.listed} indexed{coverage.limits()}"
    if not coverage.done:
        state += ", indexing incomplete"
    hits = index.search(words, limit=MAX_SHOWN + 1)
    if not hits:
        return f"No matches in the current index ({state}). A changed or unindexed file may still match."
    lines = [f"Top indexed matches for any of these terms ({state}). Use read for complete pages."]
    for hit in hits[:MAX_SHOWN]:
        title = hit.title.removeprefix(_name_words(hit.path)).strip()
        where = Passage(hit, title, 0).where(prefix)
        snippet = hit.snippet.strip() or hit.body[:CARD_CHARS].strip()
        lines.append(f"{where}\n{snippet[:CARD_CHARS]}" if snippet else where)
    if len(hits) > MAX_SHOWN:
        lines.append("More matches exist. Use more specific terms.")
    return "\n\n".join(lines)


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
    query = query_terms(task, root)
    result.words = [word.rstrip("*") for word in query]
    hits = await asyncio.to_thread(index.search, query, 80)
    result.workbook = any(h.path.lower().endswith(".xlsx") for h in hits) or bool(
        {"workbook", "spreadsheet", "xlsx", "excel"}.intersection(result.words)
    )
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

        cards = "\n\n".join(
            f"[{i}] {c.where()}:\n{c.preview()}" if c.hit.body else f"[{i}] {c.where()}" for i, c in enumerate(pool)
        )
        questions: dict[str, Question] = {
            str(i): NoulQuestion(instructions=QUESTION.format(id=i)) for i in range(len(pool))
        }
        state = f"Request:\n{head}\n\nPassages from the folder's documents:\n{cards}"
        try:
            asked = await asyncio.wait_for(s1.ask(state, questions), s1_budget_s)
        except Exception:
            pass  # A slow or unavailable judge leaves the local ranking in place.
        else:
            for i, c in enumerate(pool):
                a = asked.answers.get(str(i))
                if isinstance(a, NoulAnswer):
                    c.p = a.noul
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
            # Never lose the strongest hit just because its page is long. Keep it marked
            # as an excerpt so the agent can request the whole page before quoting it.
            if not result.shown:
                c = replace(c, hit=replace(c.hit, body=f"[Matching excerpt only]\n{c.preview()}"))
                size = len(c.hit.body) + 120
            else:
                continue
        result.shown.append(c)
        used += size
    shown = {(c.hit.path, c.hit.page) for c in result.shown}
    result.also = [c for c in ranked if (c.hit.path, c.hit.page) not in shown and c.score >= 0.15][:8]
    result.seconds = time.monotonic() - started
    return result
