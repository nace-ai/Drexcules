"""System 1 looks, so System 2 does not. Searching the code and opening files are steps of an agent's loop that need
no writing, so they are System 1's:

    what System 2 says it needs to see (its `look` call) ─┐
    what the latest failure points at (`follow`)          ├─▶ places ─▶ parts of files, as they are now ─▶ the thread
    what a new request names (scout.py)                   ─┘

A place given outright (a path, `path:line`, `path:a-b`) is opened as asked. A name is found with ripgrep and shown by
its definition. Words go to the scout: ripgrep for their terms, the best files cut into definitions, and System 1
judges which of them to show. `Seen` keeps what the thread already shows, so System 1 opens nothing twice on its own.
"""

from __future__ import annotations

import asyncio
import builtins
import hashlib
import keyword
import os
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from itertools import islice
from pathlib import Path

from drexcules import worktree
from drexcules.abilities.look.matches import Matches
from drexcules.abilities.look.matches import find as exact_matches
from drexcules.abilities.look.scout import CHUNK_LINES, SOURCE, _kind, chunks_of, scout
from drexcules.images import is_image, unescape
from drexcules.secret_files import LOADED, dotenv, names_only, secret
from drexcules.system1.client import System1
from drexcules.system1.protocol import NoulAnswer, NoulQuestion, Question
from drexcules.workspace.extract import DOCUMENTS

BUDGET = 6_000  # characters of code one look shows
WHOLE_LINES = 300  # a file this short is shown whole when asked for by path
RANGE_LINES = 600  # a range asked for outright: at most this many lines
AROUND = 30  # lines before and after a line that lies in no definition
FOLLOWED = 8  # places of one output System 1 considers
SURE = 2  # this many places that fit the budget are opened with no ask
MIN_P = 0.5
REQUESTS = 8  # lines of one look call
# A document asked for by its pages or its tab: "report.pdf pages 3-5", "book.xlsx tab Q1"
OF_DOCUMENT = re.compile(r"\s+(?:pages?\s+(?P<pages>\d[\d\s,-]*)|tab\s+(?P<tab>.+))$", re.I)
FEW_FILES = 12  # a folder of at most this many files, all short, is shown whole where a request names nothing in it
# Not the project's own code: a traceback's frames in the interpreter or an installed package
SKIP = re.compile(r"(^|/)(\.git|\.venv|venv|node_modules|site-packages|dist-packages|__pycache__|\.tox)(/|$)|^<")
TRACE = re.compile(r'File "([^"\n]+)", line (\d{1,9})(?!\d)')
PLACE = re.compile(
    r"(?<![\w.+@-])((?:[\w.+@-]+/)*[\w.+@-]+\.\w{1,8})(?::| lines? |\(|, line )(\d{1,9})(?!\d)(?:\s?[-–]\s?(\d{1,9})(?!\d))?"
)
WORD = re.compile(r"[A-Za-z_][\w.]*")
#: A line that is a shell command, not something to see: a program System 2 runs, or a flag.
COMMAND = re.compile(r"^(?:git|ls|cd|cat|grep|rg|pip|pytest|python3?)\s|(?:^|\s)--?[A-Za-z][\w-]*(?=\s|$)")
# Words of a request that name nothing
NOISE = set("in of the a an and or at from for to file files function method class def lines line see show me".split())  # noqa: SIM905
CALL = re.compile(r"([A-Za-z_][\w.]*)\s*\(")
COMMON = set(dir(builtins)) | set(keyword.kwlist) | {"self", "cls", "assertEqual", "assertTrue", "assertRaises"}
DEFINES = r"(?:def|class|function|func|fn|struct|interface|type|enum|trait|const|let|var|module)\s+{name}\b"

FOLLOW = (
    "The agent's latest command failed, and its output points at the code shown as [{id}]. Does the agent need to "
    "read this code to take its next step: is it where the failure is raised or caused, or the test that states "
    "what is expected, rather than a frame that only passes the call on?"
)
ASKED = (
    "Is the code or text shown as [{id}] what the agent asks to see (the place its words describe: where that is "
    "defined, stated or done), rather than code or text that merely uses, mentions or tests it?"
)


Find = Callable[[str, "str | None", int], Awaitable["Looked | None"]]


@dataclass
class Part:
    path: str
    start: int  # 1-based, inclusive
    end: int
    name: str
    text: str
    p: float | None = None  # System 1's judgment, where it was asked

    focus: int | None = None  # 1-based line requested by a traceback or search
    column: int = 0  # 0-based character within the focused line
    partial: bool = False  # an excerpt of a single long line

    def excerpt(self, budget: int) -> Part:
        """Keep whole lines around the requested place, or just the matching columns of an oversized line."""
        if len(self.text) <= budget:
            return self
        rows = self.text.split("\n")
        i = min(max(0, (self.focus or self.start) - self.start), len(rows) - 1)
        remaining = budget - len(rows[i])
        if remaining < 0:
            at = min(max(0, self.column - budget // 2), -remaining)
            label = f"excerpt, columns {at + 1}-{at + budget} of {len(rows[i])}"
            return replace(
                self, start=self.start + i, end=self.start + i, name=label, text=rows[i][at : at + budget], partial=True
            )
        first = last = i
        while remaining > 0:
            grew = False
            if last + 1 < len(rows) and len(rows[last + 1]) < remaining:
                last += 1
                remaining -= len(rows[last]) + 1
                grew = True
            if first > 0 and len(rows[first - 1]) < remaining:
                first -= 1
                remaining -= len(rows[first]) + 1
                grew = True
            if not grew:
                break
        return replace(
            self,
            start=self.start + first,
            end=self.start + last,
            name="excerpt",
            text="\n".join(rows[first : last + 1]),
        )

    def render(self) -> str:
        hint = ""
        # A model may assume gofmt tabs even when the checked-out file uses spaces.
        if (
            self.path.endswith(".go")
            and re.search(r"^ +\S", self.text, re.M)
            and not re.search(r"^\t", self.text, re.M)
        ):
            hint = " Indentation uses spaces. Copy it exactly."
        return f"{self.path} lines {self.start}-{self.end} ({self.name[:240]}){hint}\n{self.text}"

    def card(self, lines: int = 30, chars: int = 1200) -> str:
        head = "\n".join(self.excerpt(chars).text.splitlines()[:lines])
        return f"{self.path} lines {self.start}-{self.end} ({self.name[:240]}):\n{head}"


class Seen:
    """Disjoint line intervals still in context, invalidated when the file changes.

    An explicit request to open a location always reads it again. Only automatic
    lookups skip material already covered by the current version of a file.
    """

    def __init__(self, root: Path | None = None) -> None:
        self.root = root
        self.spans: dict[str, list[tuple[int, int]]] = {}
        self.stamps: dict[str, tuple[int, ...]] = {}

    def _stamp(self, path: str) -> tuple[int, ...]:
        if self.root is not None:
            try:
                st = (self.root / path).stat()
                metadata = st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns
                # Two same-size saves can share a timestamp, particularly on an overlay filesystem.
                # Fingerprint only bounded project text. Never put the file itself into the state.
                body = worktree.safe_text(self.root, path)
                if body is not None:
                    return (*metadata, int.from_bytes(hashlib.sha256(body.encode()).digest()[:16]))
                return metadata
            except (OSError, ValueError):
                pass
        return ()

    def add(self, path: str, start: int, end: int) -> None:
        if end < start:
            return
        stamp = self._stamp(path)
        earlier = self.spans.get(path, []) if stamp == self.stamps.get(path, stamp) else []
        merged: list[tuple[int, int]] = []
        for a, b in sorted([*earlier, (start, end)]):
            if merged and a <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        self.spans[path] = merged
        self.stamps[path] = stamp

    def _current(self, path: str) -> bool:
        if path not in self.spans:
            return False
        stamp = self.stamps.get(path)
        if stamp is not None and self._stamp(path) != stamp:
            self.forget(path)
            return False
        return True

    def snapshot(self, paths: Iterable[str]) -> Seen:
        """Validate coverage once per file for one synchronous ranking pass. Copy no source text."""
        view = Seen()
        for path in set(paths):
            if self._current(path):
                view.spans[path] = self.spans.get(path, []).copy()
        return view

    def covers(self, path: str, start: int, end: int, share: float = 0.7) -> bool:
        if end < start or not self._current(path):
            return False
        shown = sum(max(0, min(e, end) - max(s, start) + 1) for s, e in self.spans.get(path, []))
        return shown >= share * (end - start + 1)

    def forget(self, path: str) -> None:
        self.spans.pop(path, None)
        self.stamps.pop(path, None)

    def clear(self) -> None:
        self.spans.clear()
        self.stamps.clear()


@dataclass
class Looked:
    parts: list[Part] = field(default_factory=list)  # shown, in order
    also: list[str] = field(default_factory=list)  # places named only
    notes: list[str] = field(default_factory=list)  # listings, outlines, what was not found
    judged: int = 0
    seconds: float = 0.0
    s1_failed: bool = False
    unsure: bool = False  # the search in words was inconclusive

    note_budget: int = BUDGET
    document: bool = False
    method: str = "keywords"

    def fit(self, budget: int, seen: Seen | None = None) -> None:
        """Apply a single code budget across all queries. Never mark an omitted line as read."""
        left = budget
        kept: list[Part] = []
        for part in self.parts:
            if any(k.path == part.path and not k.partial and k.start <= part.start and part.end <= k.end for k in kept):
                continue
            if left <= 0 or (kept and len(part.text) > left):
                self.also.append(f"{part.path}:{part.start}-{part.end} {part.name[:120]}")
                continue
            shown = part.excerpt(left)
            if shown is not part and not shown.partial:
                missing = []
                if shown.start > part.start:
                    missing.append(f"{part.path}:{part.start}-{shown.start - 1}")
                if shown.end < part.end:
                    missing.append(f"{part.path}:{shown.end + 1}-{part.end}")
                if missing:
                    self.notes.insert(0, "Excerpt only, ask for the rest by place (" + ", ".join(missing) + ").")
            kept.append(shown)
            left -= len(shown.text)
            if seen is not None and not shown.partial:
                seen.add(shown.path, shown.start, shown.end)
        self.parts = kept
        self.note_budget = max(512, budget)
        if self.document:
            from drexcules.workspace.tools import READ_CHARS

            self.note_budget = max(self.note_budget, READ_CHARS + 512)

    def text(self) -> str:
        out = [p.render() for p in self.parts]
        notes = list(self.notes)
        if self.also:
            notes.append("Also there, not shown: " + "; ".join(self.also))
        extra = "\n\n".join(notes)
        if len(extra) > self.note_budget:
            extra = extra[: self.note_budget] + "\n[Result truncated. Request a narrower range or one file.]"
        if extra:
            out.append(extra)
        return "\n\n".join(out)

    def shown(self) -> list[dict]:
        return [
            {
                "path": p.path,
                "start": p.start,
                "end": p.end,
                "name": p.name[:240],
                **({"partial": True} if p.partial else {}),
                **({} if p.p is None else {"p": round(p.p, 3)}),
            }
            for p in self.parts
        ]


def resolve(root: Path, raw: str, folder: bool = False) -> str | None:
    """The project's file (or folder) a path means, relative to `root`: as written, or by its longest ending that
    exists there (a traceback from another checkout or a container names the same file by another path)."""
    try:
        return _resolve(root, raw, folder)
    except (OSError, RuntimeError, ValueError):
        # Free-form text and tracebacks may include invalid names or circular links.
        return None


def _resolve(root: Path, raw: str, folder: bool) -> str | None:
    raw = raw.strip().strip("'\"`(),;")
    if len(raw) > 4096 or raw.count("/") > 128 or "\x00" in raw:
        return None
    if folder and raw in (".", "./"):
        return "."
    if not raw or SKIP.search(raw):
        return None
    base, p = root.resolve(), Path(os.path.expanduser(raw))  # a ~word that is no user's stays as written
    exists = (lambda x: x.is_dir()) if folder else (lambda x: x.is_file())
    if p.is_absolute():
        try:
            rel = p.resolve().relative_to(base)
        except ValueError:
            rel = None
        if rel is not None and exists(base / rel):
            return rel.as_posix() or "."
    parts = [x for x in p.parts if x not in ("/", ".", "")]
    least = 2 if p.is_absolute() else 1  # a bare file name from elsewhere could be any file of that name here
    for k in range(len(parts) - least + 1):
        cand = Path(*parts[k:])
        full = (base / cand).resolve()
        if full.is_relative_to(base) and exists(full):
            return cand.as_posix()
    return None


def elsewhere(root: Path, raw: str) -> Path | None:
    """What a path names outside the project, if it exists: an absolute path, one from the home folder (`~/notes`),
    or an absolute one written without its first slash (`Users/work/reports`). System 2 has no `ls` and no `cat`, so
    what `look` cannot open, nothing can; a plain loop's `cat` read any path too."""
    raw = raw.strip().strip("'\"`(),;")
    if not raw or raw in (".", "..", "/"):  # "/": a word of a line ("append / storage"), not the whole disk to search
        return None
    try:
        p = Path(os.path.expanduser(raw))
        if not p.is_absolute():
            if len(p.parts) < 2 or (root / p).exists():
                return None
            p = Path("/") / p
        p = p.resolve()
        return p if p.exists() and not p.is_relative_to(root.resolve()) else None
    except (OSError, RuntimeError, ValueError):
        return None


def pointers(text: str, root: Path) -> list[tuple[str, int, int | None]]:
    """The places a text points at, in order: (file, line, end line or None). Tracebacks, `path:line` (grep, pytest,
    compilers), `path:a-b` and `path lines a-b`."""
    found: list[tuple[int, str, int, int | None]] = []
    for m in TRACE.finditer(text):
        if path := resolve(root, m[1]):
            found.append((m.start(), path, int(m[2]), None))
    for m in PLACE.finditer(text):
        if path := resolve(root, m[1]):
            end = int(m[3]) if m[3] and int(m[3]) >= int(m[2]) else None
            found.append((m.start(), path, int(m[2]), end))
    out: list[tuple[str, int, int | None]] = []
    for _, path, start, end in sorted(found):
        if start >= 1 and (path, start, end) not in out:
            out.append((path, start, end))
    return out


QUOTED = re.compile(r"""(?<!\w)(["'`])([^"'`\n]{1,180})\1(?!\w)""")
GLOB = re.compile(r"(?<![\w./])(?:[\w.-]+/|\*\*/)*[\w.*-]*\*[\w.*-]*\.[A-Za-z0-9]{1,12}\b")


def exact_requests(root: Path, text: str) -> list[str]:
    """Exact evidence from the user's words, before a generated look. No generation or shell."""
    requests = [m[0].strip() for m in re.finditer(r"^(?:refs|files|text):[ \t]*[^\n]{1,256}$", text, re.I | re.M)]
    for found in GLOB.finditer(text):
        glob = found[0]
        if ".." not in Path(glob).parts:
            requests.append(f"files: {glob}")
    for found in QUOTED.finditer(text):
        phrase = found[2].strip()
        if len(phrase) < 6 or not any(c.isalpha() for c in phrase) or phrase.startswith(("http", "/", "~")):
            continue
        # User-specified output and quoted paths are not error messages to search for.
        lead = text[max(0, found.start() - 48) : found.start()].strip()
        if re.search(
            r"\b(?:say|answer|output|print|respond|reply|return|write)(?:\s+(?:only|exactly|with))?$", lead, re.I
        ):
            continue
        if GLOB.fullmatch(phrase) or resolve(root, phrase):
            continue
        if (" " in phrase and not re.search(r"[(){}=\[\]]", phrase)) or re.search(
            r"\b(?:contain|contains|literal|message|raise|raises|mentions?|matching|search for)$", lead, re.I
        ):
            requests.append(f"text: {phrase}")
    return list(dict.fromkeys(requests))[:3]


def _plain_names(root: Path) -> set[str]:
    """Match bare words by spelling even on a case-insensitive volume.

    A single bounded listing avoids a stat per word and keeps ordinary instructions
    like "install the changes" from opening INSTALL and CHANGES. Quoted names and
    paths still use normal filesystem lookup in very large directories.
    """
    try:
        with os.scandir(root) as entries:
            return {e.name for e in islice(entries, 4096) if "." not in e.name}
    except OSError:
        return set()


def named(root: Path, text: str, most: int = 4) -> list[str]:
    """What a text names outright in the project, as lines of a look: its places (`shop/cart.py:120`, a traceback's
    frames) and the files it names by their paths (`README.md`, `tests/test_cart.py`), in order. No search and no
    model: a path is not a word to look for."""
    out = [f"{path}:{start}" + (f"-{end}" if end else "") for path, start, end in pointers(text, root)]
    held = {x.split(":")[0] for x in out}
    for m in QUOTED.finditer(text):
        raw = m[2]
        if " " in raw and (path := resolve(root, raw)) and path not in held:
            held.add(path)
            out.append(path)
    plain = None
    for token in PLACE.sub(" ", text).split():
        if len(out) >= most:
            break
        bare = token.strip("`'\"()[]{}<>:;,!?").rstrip(".")
        if not bare:
            continue
        if "/" not in bare and "." not in bare and not QUOTED.fullmatch(token.rstrip(".,;:!?")):
            if plain is None:
                plain = _plain_names(root)
            if bare not in plain:
                continue
        if (path := resolve(root, bare)) and path not in held:
            held.add(path)
            out.append(path)
    return out[:most]


def _lines(root: Path, path: str) -> list[str] | None:
    try:
        full = root / path
        if not full.is_file() or full.stat().st_size > 2_000_000:
            return None
        target = str(full.resolve())
        if secret(path) or secret(target):
            # A key's base64 padding can resemble an assignment. Only parse actual dotenv files.
            return names_only(full.read_text(errors="replace")) if dotenv(target) else []
        return full.read_text(errors="replace").splitlines()
    except (OSError, RuntimeError, ValueError):
        return None


def place(root: Path, path: str, start: int, end: int | None) -> Part | None:
    """A place as a part of its file: the lines asked for, or the definition a single line lies in."""
    lines = _lines(root, path)
    if not lines or not 1 <= start <= len(lines) or (end is not None and end < start):
        return None
    if end is not None:
        end = min(end, len(lines), start + RANGE_LINES - 1)
        return Part(path, start, end, "the lines asked for", "\n".join(lines[start - 1 : end]))
    if len(lines[start - 1]) > BUDGET:
        return Part(path, start, start, "the requested line", lines[start - 1])
    for c in chunks_of(path, "\n".join(lines)):
        if c.start <= start <= c.end and c.name != "module code":
            return Part(path, c.start, c.end, c.name, c.text, focus=start)
    s, e = max(1, start - AROUND), min(len(lines), start + AROUND)
    return Part(path, s, e, f"around line {start}", "\n".join(lines[s - 1 : e]), focus=start)


def _document(root: Path, path: str, pages: str | None = None, tab: str | None = None) -> str:
    """A PDF, Word file or workbook as its text, through the workspace's reader: its first pages, or the pages or
    the tab asked for. Without the packages that read them, the reply says which to install."""
    from drexcules.workspace.tools import read_document

    try:
        if secret(path) or secret(str((root / path).resolve())):
            return f"{path}: contents withheld (credential file)"
        _, text = read_document(root / path, root, pages=pages, tab=tab)
    except Exception as e:  # a damaged or protected file: say so, as a reader would
        text = f"could not be read ({type(e).__name__}: {e})"
    return f"{path}\n{text}"


def _file(root: Path, path: str, budget: int) -> tuple[Part | None, str]:
    """A file asked for by its path alone: whole when short, else its outline; a document as its text."""
    target = str((root / path).resolve())
    protected = secret(path) or secret(target)
    if protected and not dotenv(target):
        return None, f"{path}: contents withheld (credential file)"
    if not protected and Path(path).suffix.lower() in DOCUMENTS:
        return None, _document(root, path)
    if not protected and is_image(Path(path)):  # the tool result carries the image itself (`drexcules.images`)
        return None, f"{path}: an image, attached to this result"
    lines = _lines(root, path)
    if lines is None or "\x00" in "".join(lines[:20]):
        return None, f"{path}: not a text file that can be shown"
    body = "\n".join(lines)
    if protected:
        return Part(path, 1, max(len(lines), 1), "the names it sets", body), LOADED.format(path=path)
    if len(lines) == 1 or (len(lines) <= WHOLE_LINES and len(body) <= max(budget, 2_000) * 2):
        return Part(path, 1, max(len(lines), 1), "the whole file", body), ""
    defs = sorted(
        (c for c in chunks_of(path, body) if c.name != "module code" and not c.name.endswith("(cont.)")),
        key=lambda c: c.start,
    )
    if not defs:
        head = min(len(lines), CHUNK_LINES)
        note = ""
        if head < len(lines):
            note = f"{path} has {len(lines)} lines. Ask for more by place ({path}:{head + 1}-{min(len(lines), head + CHUNK_LINES)})."
        return Part(path, 1, head, "its first lines", "\n".join(lines[:head])), note
    listed = "\n".join(f"  {c.start}-{c.end}  {c.name}" for c in defs[:150])
    return None, f"{path} has {len(lines)} lines. Its parts:\n{listed}\nAsk for one by name or by place ({path}:a-b)."


def listing(root: Path, folder: str) -> str:
    base = root / folder
    try:
        entries = sorted(base.iterdir(), key=lambda p: (_is_file(p), p.name))
    except OSError:
        return f"{folder}: cannot be listed"
    names = [p.name + ("/" if _is_dir(p) else "") for p in entries if not SKIP.search(p.name)]
    more = f" ... and {len(names) - 200} more" if len(names) > 200 else ""
    return f"{folder.rstrip('/')}/ holds: " + ", ".join(names[:200]) + more


def orient(root: Path, budget: int = BUDGET, at: Path | None = None) -> Looked:
    """Where a request names nothing the search finds ("run the tests and fix what is wrong"): the folder, and its
    files where they are few and short. What `ls` and `cat` at the start of a plain loop's run gave System 2.
    `at`: a folder outside the project that the request names, shown by its full path instead."""
    top, prefix = (at, f"{at}/") if at is not None else (root, "")
    out = Looked(notes=[listing(root, str(at) if at is not None else ".")], note_budget=max(512, budget))
    paths: list[str] = []
    for base, dirs, names in os.walk(top):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not SKIP.search(d))
        paths += [prefix + os.path.relpath(os.path.join(base, n), top) for n in sorted(names) if not n.startswith(".")]
        if len(paths) > FEW_FILES:
            return out
    texts = [
        p for p in paths if Path(p).suffix.lower() not in DOCUMENTS and not (root / p).is_symlink()
    ]  # a document is opened when asked for
    parts = [part for path in texts if (part := _file(root, path, budget)[0]) and part.name == "the whole file"]
    if sum(len(part.text) for part in parts) <= budget:
        out.parts = parts
    out.fit(budget)
    return out


async def _scored(root: Path, names: list[str], scope: list[str]) -> tuple[list[tuple[float, Part]], bool]:
    """Look up all names in one bounded scan, then parse and rank the matching definitions off the event loop."""
    tails = {n: n.split(".")[-1] for n in names}
    found = await exact_matches(root, sorted(set(tails.values())), scope=tuple(dict.fromkeys(scope)))
    return await asyncio.to_thread(_rank, root, tails, found, bool(scope)), found.partial


def _rank(root: Path, tails: dict[str, str], found: Matches, scoped: bool) -> list[tuple[float, Part]]:
    """Score a definition 4, a likely one 2 and a use 0.5. Prefer code over docs and tests unless scoped."""
    hits = found.hits
    scored: list[tuple[float, Part]] = []
    files = sorted(
        {p for per in hits.values() for p in per if Path(p).suffix in SOURCE and not SKIP.search(p)},
        key=lambda p: (-sum(len(hits[n].get(p, [])) for n in hits), p),
    )
    for path in files[:30]:
        lines = _lines(root, path)
        if lines is None:
            continue
        for c in chunks_of(path, "\n".join(lines)):
            score = 0.0
            for full, tail in tails.items():
                if not any(c.start <= n <= c.end for n in hits.get(tail, {}).get(path, [])):
                    continue
                defined = c.name.split(" ", 1)[-1]  # "def Cart.total" -> "Cart.total"
                if defined == full or (defined.split(".")[-1] == tail and "." not in full):
                    score += 4.0
                elif re.search(DEFINES.format(name=re.escape(tail)), c.text) or re.search(
                    rf"^\s*{re.escape(tail)}\s*[:=]", c.text, re.M
                ):
                    score += 2.0
                else:
                    score += 0.5
            if score:
                scored.append((score * (1.0 if scoped else _kind(path)), Part(path, c.start, c.end, c.name, c.text)))
    return sorted(scored, key=lambda sp: -sp[0])


async def _named(root: Path, names: list[str], scope: list[str], budget: int, out: Looked, strict: bool) -> bool:
    """Names shown by their definitions; where none is found, by the parts that use them most (`strict`: not at
    all, for words that may not be names). Whether any was shown."""
    scored, partial = await _scored(root, names, scope)
    if partial:
        out.notes.append("Identifier scan incomplete. Narrow the search to a file or directory.")
    defines = [p for s, p in scored if s >= 1.0] or ([] if strict else [p for _, p in scored[:3]])
    if not defines:
        return partial and all(_codelike(w) for w in names)
    used = sum(len(p.text) for p in out.parts)
    shown: list[Part] = []
    for part in defines:
        if shown and used + len(part.text) > budget:
            continue
        shown.append(part)
        used += len(part.text)
    out.parts += shown
    rest = [p for _, p in scored if p not in shown]
    out.also += [f"{p.path}:{p.start}-{p.end} {p.name}" for p in rest[:12]]
    if len(rest) > 12:
        out.also.append(f"{len(rest) - 12} more places")
    return True


def _whole(root: Path, line: str) -> str | None:
    """The line as one path, when it is one: a path outside the project, or a name with spaces in it (which the
    reading of a line word by word would cut apart). Relative to the project, or absolute outside it."""
    raw = unescape(line)  # a path pasted from a shell: `Screenshot\ 2026.png`
    if (p := elsewhere(root, raw)) is not None:
        return p.as_posix()
    try:
        return raw if " " in raw and (root / raw).exists() else None
    except (OSError, RuntimeError, ValueError):
        return None


def _show(root: Path, path: str, budget: int, out: Looked) -> None:
    if (root / path).is_dir():
        out.notes.append(listing(root, path))
        return
    out.document |= Path(path).suffix.lower() in DOCUMENTS
    part, note = _file(root, path, budget)
    if part:
        out.parts.append(part)
    if note:
        out.notes.append(note)


def _listed_folder(root: Path, line: str) -> str | None:
    """Accept a folder with a short listing label in either position."""
    if (m := re.fullmatch(r"(?:list (?:files|contents)(?: in| of)? |(?:folder|directory):\s*)(.+)", line, re.I)) or (
        m := re.fullmatch(r"(.+?)\s+\(?(?:folder|directory) listing\)?", line, re.I)
    ):
        raw = m[1]
    else:
        return None
    return resolve(root, raw.strip("<>"), folder=True)


async def _one(
    root: Path, line: str, s1: System1 | None, budget: int, out: Looked, find: Find | None, documents: Path | None
) -> None:
    """One line of a look call."""
    if line.lower().startswith("docs:"):
        from drexcules.abilities.documents.scout import lookup

        if documents is None:
            out.notes.append("No document folder is selected for this request.")
        else:
            prefix = "" if documents == root else f"{documents}/"
            out.notes.append(await asyncio.to_thread(lookup, documents, line[5:].strip(), prefix))
        return
    if line.lower().startswith("git:"):
        if match := worktree.SCOPE.fullmatch(line):
            out.notes.append((await worktree.inspect(root, match[1].lower(), budget, match[2])).text)
        else:
            out.notes.append(
                "Use git:status, git:changes, git:staged, git:unstaged or git:untracked with an optional path."
            )
        return
    if query := re.fullmatch(r"(refs|text|files):\s*(.+)", line, re.I):
        await exact(root, query[1].lower(), query[2], budget, out)
        return
    if of := OF_DOCUMENT.search(line):  # report.pdf pages 3-5, book.xlsx tab Q1
        path = _whole(root, line[: of.start()]) or resolve(root, line[: of.start()])
        if path and Path(path).suffix.lower() in DOCUMENTS:
            out.document = True
            out.notes.append(_document(root, path, of["pages"], of["tab"]))
            return
    if path := _whole(root, line):
        _show(root, path, budget, out)
        return
    if folder := _listed_folder(root, line):
        out.notes.append(listing(root, folder))
        return
    for path, start, end in pointers(line, root):
        if part := place(root, path, start, end):
            out.parts.append(part)
    rest = PLACE.sub(" ", line)
    files: list[str] = []
    folders: list[str] = []
    words: list[str] = []
    for token in rest.replace(",", " ").split():
        bare = token.strip("`'\"()[]:;")
        # a file named without a dot (Makefile, Dockerfile) is a file too: it was searched for as a word, and found
        # nothing (Terminal-Bench 4.1, 21 Nov 2026)
        if ("/" in bare or "." in bare or _is_file(root / bare)) and (path := resolve(root, bare)):
            files.append(path)
        elif (("/" in bare) or bare in (".", "..") or _is_dir(root / bare)) and (folder := resolve(root, bare, True)):
            folders.append(folder)
        elif (other := elsewhere(root, bare)) is not None:
            (folders if other.is_dir() else files).append(other.as_posix())
        elif "/" in bare or bare == ".." or bare.startswith("~"):
            pass  # a path that is not there: no meaning to search for (below: "no such file here")
        elif bare and bare.lower() not in NOISE:
            words.append(bare.removesuffix("()"))
    # A walk costs 60 to 300 asks of System 1. Looks of a missing path, a parent folder, a command or a name no file
    # holds walked the whole project and found nothing System 2 used: a third of what its looks' walks cost
    # (SWE-bench with DeepSeek, 2 Dec 2026).
    if command := bool(COMMAND.search(line)):
        out.notes.append(f'"{line[:200]}" is a command: run it with bash. A look opens files and finds code.')
        words = []
    has_name = any(_codelike(w) for w in words)
    phrase = len(words) >= 3 and not has_name  # words of the language: a question, no names
    limit = 12 if files and has_name else 4
    if words and len(words) <= limit and not phrase and all(WORD.fullmatch(w) for w in words):
        # a few words that could each be a name: an ordinary word (total, retry) counts as one when a path comes
        # with it, or when the code defines it
        strict = not (files or folders) and not has_name
        if await _named(root, words, files + folders, budget, out, strict):
            return
        if all(_codelike(w) for w in words):
            out.notes.append(f'Nothing found for "{line[:200]}": no file here names {", ".join(words)}.')
            return
    if words:  # words of the language, or names among them: System 1 judges what the search finds
        # in the folder the line names, when that lies outside the project: the search is of one tree
        where = next((f for f in folders if f.startswith("/")), None)
        # The project is walked as a tree (`abilities/search`): words that name nothing the code names still find
        # their place. A folder or file named in the line is the walk's scope, wherever it is (intern's
        # `Store.place`); where no walk can run there (documents), it is searched by keywords.
        scope = where or next((x for x in [*folders, *files] if x != "."), None)
        if find is not None and (walked := await find(line, scope, budget)) is not None:
            out.parts += walked.parts
            out.also += walked.also
            out.notes += walked.notes
            out.judged += walked.judged
            out.unsure = out.unsure or walked.unsure
            return
        found = await scout(
            Path(where) if where else root,
            " ".join(words) if where else line,
            s1 if find is None else None,  # No second round of decisions on timeout or unavailable scope.
            budget,
            None,
            question=ASKED,
            lead="The agent asks to see",
        )
        prefix = f"{where}/" if where else ""
        out.judged += found.judged
        out.s1_failed = out.s1_failed or found.s1_failed
        for c in found.chunks:
            out.parts.append(Part(prefix + c.path, c.start, c.end, c.name, c.text, c.p))
        out.also += [f"{prefix}{c.path}:{c.start}-{c.end} {c.name}" for c in found.also]
        if not found.chunks:
            out.notes.append(f'Nothing found for "{line[:200]}": say it with other names, or name a path.')
            if where:  # what the folder holds, so the next request can name a file: documents are not searched here
                out.notes.append(listing(root, where))
        return
    for path in [*files, *folders]:
        _show(root, path, budget, out)
    if not (files or folders or pointers(line, root) or command):
        out.notes.append(f'Nothing found for "{line[:200]}": no such file here.')


def _is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except (OSError, RuntimeError, ValueError):
        return False


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, RuntimeError, ValueError):  # an invalid name
        return False


def _codelike(word: str) -> bool:
    """A name of the code rather than a word of the language: snake_case, CamelCase, dotted, or with digits."""
    return bool(re.search(r"[_.\d]|[a-z][A-Z]", word)) or (word[:1].isupper() and not word.isupper())


async def look(
    root: Path,
    what: str,
    s1: System1 | None,
    seen: Seen,
    budget: int = BUDGET,
    find: Find | None = None,
    *,
    documents: Path | None = None,
) -> Looked:
    """What System 2 asked to see, found and opened. `find`: the walk of the project's tree, for a line of words
    (question, scope, budget); it answers None when no walk can run, and the search by keywords runs instead."""
    started = time.monotonic()
    out = Looked()
    lines = list(dict.fromkeys(x.strip() for x in what.splitlines() if x.strip()))
    for line in lines[:REQUESTS]:
        if len(line) > 4096 or "\x00" in line:
            out.notes.append("Invalid lookup. Use a short symbol, phrase or location.")
            continue
        await _one(root, line, s1, budget, out, find, documents)
    if len(lines) > REQUESTS:
        out.notes.append(f"Only the first {REQUESTS} locations were processed. Ask for the rest separately.")
    out.fit(budget, seen)
    out.seconds = time.monotonic() - started
    return out


async def follow(
    root: Path,
    text: str,
    s1: System1 | None,
    seen: Seen,
    state: str,
    budget: int = BUDGET,
    nearby: list[tuple[str, int, int | None]] | None = None,
) -> Looked:
    """System 1's own look: the code a failed command's output points at and the thread does not show yet, and one
    step further, what the last line it points at calls (a failing assertion sits in the test; the fault is in what
    it called). A couple of places that fit the budget are opened as they are; among more, System 1 judges which the
    next step needs."""
    started = time.monotonic()
    out = Looked()
    parts: list[Part] = []
    named = [*pointers(text, root), *(nearby or [])]

    def add(part: Part | None) -> None:
        if part is None or seen.covers(part.path, part.start, part.end):
            return
        if not any(p.path == part.path and p.start == part.start for p in parts):
            parts.append(part)

    for path, start, end in reversed(named):  # the last named lies nearest the failure
        add(place(root, path, start, end))
    if named:
        path, line, _ = named[-1]
        source = _lines(root, path) or []
        called = [n.split(".")[-1] for n in CALL.findall(source[line - 1])] if line <= len(source) else []
        called = [n for n in dict.fromkeys(called) if n not in COMMON][:4]
        if called:
            scored, _ = await _scored(root, called, [])
            for score, part in scored[:3]:
                if score >= 2.0:  # a definition, not a use
                    add(part)
    parts = parts[:FOLLOWED]
    if not parts:
        return out
    if s1 is not None and (len(parts) > SURE or sum(len(p.text) for p in parts) > budget):
        cards = "\n\n".join(f"[{i}] {p.card()}" for i, p in enumerate(parts))
        questions: dict[str, Question] = {
            str(i): NoulQuestion(instructions=FOLLOW.format(id=i)) for i in range(len(parts))
        }
        asked = await s1.ask(f"{state}\n\nCode the output points at:\n{cards}", questions)
        out.judged = len(parts)
        for i, p in enumerate(parts):
            answer = asked.answers.get(str(i))
            p.p = answer.noul if isinstance(answer, NoulAnswer) else None
        out.s1_failed = all(p.p is None for p in parts)
        if not out.s1_failed:  # System 1 down: the order of the output stands
            parts = sorted((p for p in parts if (p.p or 0.0) >= MIN_P), key=lambda p: -(p.p or 0.0))
    out.parts = parts
    out.fit(budget, seen)
    out.seconds = time.monotonic() - started
    return out


async def exact(root: Path, mode: str, query: str, budget: int, out: Looked, *, scope: tuple[str, ...] = ()) -> None:
    """Exact references and literals show the matching lines in context, including uses and tests."""
    if mode == "refs" and not query.isidentifier():
        out.notes.append("refs: takes one identifier. For a literal phrase or punctuation, use text: instead.")
        return
    found = await exact_matches(root, [query], word=mode == "refs", files=mode == "files", scope=scope)
    paths = found.hits.get(query, {})
    label = f"{mode}: {query[:120]}"
    caveat = " Scan incomplete. Narrow the request." if found.partial else ""
    if not paths:
        out.notes.append(f"{label} — {'no result before the limit' if found.partial else 'no matches'}.{caveat}")
        return
    if mode == "files":
        listed = sorted(paths)
        names = "\n".join(listed[:120])
        out.notes.append(f"{label} — {len(listed)} files.{caveat}\n{names[:budget]}")
        if len(names) > budget or len(listed) > 120:
            out.notes.append("File list truncated. Give a narrower glob.")
        return
    out.notes.append(
        f"{label} — {found.count} matching line{'s' if found.count != 1 else ''} "
        f"in {len(paths)} file{'s' if len(paths) != 1 else ''}.{caveat}"
    )
    add_windows(root, paths, label, [query], budget, out, word=mode == "refs")


def add_windows(
    root: Path,
    paths: dict[str, list[int]],
    label: str,
    terms: list[str],
    budget: int,
    out: Looked,
    *,
    word: bool,
    pad: int = 3,
) -> None:
    """Show a bounded window for each distinct matching line. All alternatives share the same budget."""
    pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, terms)) + r")\b") if word else None
    left = budget - sum(len(p.text) for p in out.parts)
    for path in sorted(paths):
        if left <= 0 or len(out.parts) >= 40:
            if len(out.also) < 30:
                out.also.append(f"{path}:{paths[path][0]}")
            continue
        lines = _lines(root, path)
        if not lines:
            continue
        for start, end in ranges(paths[path], len(lines), pad):
            text = "\n".join(lines[start - 1 : end])
            if (len(text) <= left or (left > 0 and not out.parts)) and len(out.parts) < 40:
                hit = next(n for n in paths[path] if start <= n <= end)
                line = lines[hit - 1]
                match = pattern.search(line) if pattern else None
                column = match.start() if match else min((pos for q in terms if (pos := line.find(q)) >= 0), default=0)
                out.parts.append(Part(path, start, end, label, text, focus=hit, column=column))
                left -= len(text)
            elif len(out.also) < 30:
                out.also.append(f"{path}:{start}-{end}")


def ranges(numbers: list[int], size: int, pad: int = 3) -> list[tuple[int, int]]:
    """Merge nearby hits into a single window. Never claim a line beyond the current file."""
    spans: list[tuple[int, int]] = []
    for n in sorted(numbers):
        if not 1 <= n <= size:
            continue
        start, end = max(1, n - pad), min(size, n + pad)
        if spans and start <= spans[-1][1] + 1 and end - spans[-1][0] < 50:
            start, _ = spans.pop()
        spans.append((start, end))
    return spans


def focused(root: Path, text: str) -> list[str]:
    """A request naming a long file and a symbol needs the definition, even below the end of an outline."""
    asked = named(root, text)
    result: list[str] = exact_requests(root, text)
    for path in asked:
        if ":" in path or Path(path).suffix not in SOURCE or secret(path):
            result.append(path)
            continue
        lines = _lines(root, path)
        if not lines or (len(lines) <= WHOLE_LINES and sum(map(len, lines)) <= BUDGET):
            result.append(path)
            continue
        identifiers = {w.rstrip(".") for w in WORD.findall(text.replace(path, " "))}
        identifiers.update(w.rsplit(".", 1)[-1] for w in list(identifiers) if "." in w)
        matches = []
        for chunk in chunks_of(path, "\n".join(lines)):
            if chunk.name == "module code" or chunk.name.endswith("(cont.)"):
                continue
            name = chunk.name.partition(" ")[2]
            tail = name.rsplit(".", 1)[-1]
            if name in identifiers or (tail in identifiers and tail.lower() not in NOISE):
                matches.append(f"{path}:{chunk.start}-{chunk.end}")
        result.extend(matches[:3] or [path])
    return result[:REQUESTS]
