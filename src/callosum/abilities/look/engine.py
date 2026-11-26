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

import builtins
import keyword
import os
import re
import shlex
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from callosum.abilities.look.scout import CHUNK_LINES, RG, SOURCE, _kind, _run, chunks_of, scout
from callosum.images import is_image, unescape
from callosum.system1.client import System1
from callosum.system1.protocol import NoulAnswer, NoulQuestion, Question
from callosum.workspace.extract import DOCUMENTS

BUDGET = 6_000  # characters of code one look shows
WHOLE_LINES = 300  # a file this short is shown whole when asked for by path, or found by a search
# A file asked for by its path alone is shown whole up to this many characters, what one bash result shows
# (`tools.bounded`): System 2 named it, so `cat` would show it the same. Its outline came back for a 414-line config
# of 16k characters, and System 2 read it with `cat` (Terminal-Bench 4.1, 21 Nov 2026).
WHOLE_CHARS = 20_000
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
TRACE = re.compile(r'File "([^"\n]+)", line (\d+)')
PLACE = re.compile(r"((?:[\w.+@-]+/)*[\w.+@-]+\.\w{1,8})(?::| lines? |\(|, line )(\d+)(?:\s?[-–]\s?(\d+))?")
WORD = re.compile(r"[A-Za-z_][\w.]*")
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

    def render(self) -> str:
        return f"{self.path} lines {self.start}-{self.end} ({self.name})\n{self.text}"

    def card(self, lines: int = 30, chars: int = 1200) -> str:
        head = "\n".join(self.text.splitlines()[:lines])[:chars]
        return f"{self.path} lines {self.start}-{self.end} ({self.name}):\n{head}"


class Seen:
    """The lines of each file the thread already shows."""

    def __init__(self) -> None:
        self.spans: dict[str, list[tuple[int, int]]] = {}

    def add(self, path: str, start: int, end: int) -> None:
        self.spans.setdefault(path, []).append((start, end))

    def covers(self, path: str, start: int, end: int, share: float = 0.7) -> bool:
        lines = set(range(start, end + 1))
        shown = {n for s, e in self.spans.get(path, []) for n in range(max(s, start), min(e, end) + 1)}
        return len(shown) >= share * len(lines)

    def forget(self, path: str) -> None:  # the file changed: what was shown of it is no longer what it holds
        self.spans.pop(path, None)


@dataclass
class Looked:
    parts: list[Part] = field(default_factory=list)  # shown, in order
    also: list[str] = field(default_factory=list)  # places named only
    notes: list[str] = field(default_factory=list)  # listings, outlines, what was not found
    judged: int = 0
    seconds: float = 0.0
    s1_failed: bool = False
    unsure: bool = False  # a search in words System 1 was not sure of: the agent may search for itself

    def text(self) -> str:
        out = [p.render() for p in self.parts] + self.notes
        if self.also:
            out.append("Also there, not shown: " + "; ".join(self.also))
        return "\n\n".join(out)

    def shown(self) -> list[dict]:
        return [
            {
                "path": p.path,
                "start": p.start,
                "end": p.end,
                "name": p.name,
                **({} if p.p is None else {"p": round(p.p, 3)}),
            }
            for p in self.parts
        ]


def resolve(root: Path, raw: str, folder: bool = False) -> str | None:
    """The project's file (or folder) a path means, relative to `root`: as written, or by its longest ending that
    exists there (a traceback from another checkout or a container names the same file by another path)."""
    raw = raw.strip().strip("'\"`(),;")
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
    p = Path(os.path.expanduser(raw))
    try:
        if not p.is_absolute():
            if len(p.parts) < 2 or (root / p).exists():
                return None
            p = Path("/") / p
        p = p.resolve()
        return p if p.exists() and not p.is_relative_to(root.resolve()) else None
    except OSError:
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


def named(root: Path, text: str, most: int = 4) -> list[str]:
    """What a text names outright in the project, as lines of a look: its places (`shop/cart.py:120`, a traceback's
    frames) and the files it names by their paths (`README.md`, `tests/test_cart.py`), in order. No search and no
    model: a path is not a word to look for."""
    out = [f"{path}:{start}" + (f"-{end}" if end else "") for path, start, end in pointers(text, root)]
    held = {x.split(":")[0] for x in out}
    for token in PLACE.sub(" ", text).split():
        bare = token.strip("`'\"()[]{}<>:;,.!?")
        if ("/" in bare or "." in bare) and (path := resolve(root, bare)) and path not in held:
            held.add(path)
            out.append(path)
    return out[:most]


def _lines(root: Path, path: str) -> list[str] | None:
    try:
        full = root / path
        if full.stat().st_size > 2_000_000:
            return None
        return full.read_text(errors="replace").splitlines()
    except OSError:
        return None


def place(root: Path, path: str, start: int, end: int | None) -> Part | None:
    """A place as a part of its file: the lines asked for, or the definition a single line lies in."""
    lines = _lines(root, path)
    if not lines or start > len(lines):
        return None
    if end is not None:
        end = min(end, len(lines), start + RANGE_LINES - 1)
        return Part(path, start, end, "the lines asked for", "\n".join(lines[start - 1 : end]))
    for c in chunks_of(path, "\n".join(lines)):
        if c.start <= start <= c.end and c.name != "module code":
            return Part(path, c.start, c.end, c.name, c.text)
    s, e = max(1, start - AROUND), min(len(lines), start + AROUND)
    return Part(path, s, e, f"around line {start}", "\n".join(lines[s - 1 : e]))


def _document(root: Path, path: str, pages: str | None = None, tab: str | None = None) -> str:
    """A PDF, Word file or workbook as its text, through the workspace's reader: its first pages, or the pages or
    the tab asked for. Without the packages that read them, the reply says which to install."""
    from callosum.workspace.tools import read_document

    try:
        _, text = read_document(root / path, root, pages=pages, tab=tab)
    except Exception as e:  # a damaged or protected file: say so, as a reader would
        text = f"could not be read ({type(e).__name__}: {e})"
    return f"{path}\n{text}"


def _file(root: Path, path: str, budget: int, asked: bool = False) -> tuple[Part | None, str]:
    """A file asked for by its path alone: whole when short, else its outline; a document as its text. `asked`:
    System 2 named it, so whole up to what a command's result shows (WHOLE_CHARS), whatever its length in lines."""
    if Path(path).suffix.lower() in DOCUMENTS:
        return None, _document(root, path)
    if is_image(Path(path)):  # the tool result carries the image itself (`callosum.images`)
        return None, f"{path}: an image, attached to this result"
    lines = _lines(root, path)
    if lines is None or "\x00" in "".join(lines[:20]):
        return None, f"{path}: not a text file that can be shown"
    body = "\n".join(lines)
    if (asked and len(body) <= WHOLE_CHARS) or (len(lines) <= WHOLE_LINES and len(body) <= max(budget, 2_000) * 2):
        return Part(path, 1, max(len(lines), 1), "the whole file", body), ""
    defs = [c for c in chunks_of(path, body) if c.name != "module code" and not c.name.endswith("(cont.)")]
    if not defs:
        head = min(len(lines), CHUNK_LINES)
        note = f"{path} has {len(lines)} lines; ask for more of it by place ({path}:{head + 1}-{head + CHUNK_LINES})."
        return Part(path, 1, head, "its first lines", "\n".join(lines[:head])), note
    listed = "\n".join(f"  {c.start}-{c.end}  {c.name}" for c in defs[:150])
    return None, f"{path} has {len(lines)} lines. Its parts:\n{listed}\nAsk for one by name or by place ({path}:a-b)."


def _listing(root: Path, folder: str) -> str:
    base = root / folder
    try:
        entries = sorted(base.iterdir(), key=lambda p: (p.is_file(), p.name))
    except OSError:
        return f"{folder}: cannot be listed"
    names = [p.name + ("/" if p.is_dir() else "") for p in entries if not SKIP.search(p.name)]
    more = f" ... and {len(names) - 200} more" if len(names) > 200 else ""
    return f"{folder.rstrip('/')}/ holds: " + ", ".join(names[:200]) + more


def orient(root: Path, budget: int = BUDGET, at: Path | None = None) -> Looked:
    """Where a request names nothing the search finds ("run the tests and fix what is wrong"): the folder, and its
    files where they are few and short. What `ls` and `cat` at the start of a plain loop's run gave System 2.
    `at`: a folder outside the project that the request names, shown by its full path instead."""
    top, prefix = (at, f"{at}/") if at is not None else (root, "")
    out = Looked(notes=[_listing(root, str(at) if at is not None else ".")])
    paths: list[str] = []
    for base, dirs, names in os.walk(top):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not SKIP.search(d))
        paths += [prefix + os.path.relpath(os.path.join(base, n), top) for n in sorted(names) if not n.startswith(".")]
        if len(paths) > FEW_FILES:
            return out
    texts = [p for p in paths if Path(p).suffix.lower() not in DOCUMENTS]  # a document is opened when asked for
    parts = [part for path in texts if (part := _file(root, path, budget)[0]) and part.name == "the whole file"]
    if sum(len(part.text) for part in parts) <= budget:
        out.parts = parts
    return out


async def _grep(root: Path, names: list[str], scope: list[str]) -> dict[str, dict[str, list[int]]]:
    """Where each name occurs as a whole word: name -> file -> lines."""
    flags = ["-n", "-w", "-F", "-o", *[x for n in names for x in ("-e", n)]]
    where = scope or ["."]
    if RG:
        out = await _run(
            RG,
            "--no-config",
            "--no-ignore-parent",
            "--no-heading",
            "-H",
            "--max-filesize",
            "2M",
            *flags,
            "--",
            *where,
            cwd=root,
        )
    else:
        out = await _run("git", "grep", *flags, "--", *where, cwd=root)
        if not out:  # no git either
            out = await _run(
                "grep", "-r", "-H", "--exclude-dir=.git", "--exclude-dir=node_modules", *flags, *where, cwd=root
            )
    found: dict[str, dict[str, list[int]]] = {}
    for line in out.splitlines():
        bits = line.split(":", 2)
        if len(bits) == 3 and bits[1].isdigit():
            path = bits[0].removeprefix("./")
            if Path(path).suffix in SOURCE and not SKIP.search(path):
                found.setdefault(bits[2], {}).setdefault(path, []).append(int(bits[1]))
    return found


async def _scored(root: Path, names: list[str], scope: list[str]) -> list[tuple[float, Part]]:
    """The parts of files that hold the names, best first: 4 a name for its definition, 2 for a likely one (an
    assignment, a definition inside the part), 0.5 for a use; code over docs and tests unless a scope is given."""
    tails = {n: n.split(".")[-1] for n in names}
    hits = await _grep(root, sorted(set(tails.values())), scope)
    scored: list[tuple[float, Part]] = []
    files = sorted({p for per in hits.values() for p in per}, key=lambda p: -sum(len(hits[n].get(p, [])) for n in hits))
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
                scored.append((score * (_kind(path) if not scope else 1.0), Part(path, c.start, c.end, c.name, c.text)))
    return sorted(scored, key=lambda sp: -sp[0])


async def _named(root: Path, names: list[str], scope: list[str], budget: int, out: Looked, strict: bool) -> bool:
    """Names shown by their definitions; where none is found, by the parts that use them most (`strict`: not at
    all, for words that may not be names). Whether any was shown."""
    scored = await _scored(root, names, scope)
    defines = [p for s, p in scored if s >= 1.0] or ([] if strict else [p for _, p in scored[:3]])
    if not defines:
        return False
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
    except OSError:
        return None


def _show(root: Path, path: str, budget: int, out: Looked) -> None:
    if (root / path).is_dir():
        out.notes.append(_listing(root, path))
        return
    shown = sum(len(p.text) for p in out.parts)  # one look's whole files fit in one result, as one `cat` of them would
    part, note = _file(root, path, budget, asked=shown < WHOLE_CHARS)
    if part is not None and part.name == "the whole file" and shown + len(part.text) > WHOLE_CHARS and out.parts:
        part, note = _file(root, path, budget)  # past what one result shows: its outline, to ask for parts of it
    if part:
        out.parts.append(part)
    if note:
        out.notes.append(note)


async def _one(
    root: Path,
    line: str,
    s1: System1 | None,
    budget: int,
    out: Looked,
    find: Find | None = None,
    names_only: bool = False,
) -> None:
    """One line of a look call. `names_only`: names are opened by their definitions, and words are not searched."""
    if of := OF_DOCUMENT.search(line):  # report.pdf pages 3-5, book.xlsx tab Q1
        path = _whole(root, line[: of.start()]) or resolve(root, line[: of.start()])
        if path and Path(path).suffix.lower() in DOCUMENTS:
            out.notes.append(_document(root, path, of["pages"], of["tab"]))
            return
    if path := _whole(root, line):
        _show(root, path, budget, out)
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
        if ("/" in bare or "." in bare) and (path := resolve(root, bare)):
            files.append(path)
        elif (("/" in bare) or bare in (".", "..") or (root / bare).is_dir()) and (folder := resolve(root, bare, True)):
            folders.append(folder)
        elif (other := elsewhere(root, bare)) is not None:
            (folders if other.is_dir() else files).append(other.as_posix())
        elif bare and bare.lower() not in NOISE:
            words.append(bare.removesuffix("()"))
    phrase = len(words) >= 3 and not any(_codelike(w) for w in words)  # words of the language: a question, no names
    if words and len(words) <= 4 and not phrase and all(WORD.fullmatch(w) for w in words):
        # a few words that could each be a name: an ordinary word (total, retry) counts as one when a path comes
        # with it, or when the code defines it
        strict = names_only or (not (files or folders) and not any(_codelike(w) for w in words))
        if await _named(root, words, files + folders, budget, out, strict):
            return
    if words and names_only:
        return
    if words:  # words, or names no file holds: System 1 judges what the search finds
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
            s1,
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
                out.notes.append(_listing(root, where))
        return
    for path in [*files, *folders]:
        _show(root, path, budget, out)
    if not (files or folders or pointers(line, root)):
        out.notes.append(f'Nothing found for "{line[:200]}": no such file here.')


def searched(command: str) -> str:
    """What a search command of System 2's looks for, as lines of a look: the patterns of its greps (`grep -rn
    "def total\\|class Cart" src` -> total, Cart in src), the names `find` matches. "" when it says nothing to look
    for (`ls -R`, `tree`)."""
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        return ""
    lines: list[str] = []
    prog, args = "", []
    for w in [*words, "|"]:
        if w in ("|", "||", "&&", ";", "&"):
            lines += _searched(prog, args)
            prog, args = "", []
        elif not prog:
            prog = os.path.basename(w)
        else:
            args.append(w)
    return "\n".join(dict.fromkeys(line for line in lines if line))[:600]


def _searched(prog: str, args: list[str]) -> list[str]:
    if prog == "xargs":  # `find ... | xargs grep -n x`
        rest = [a for a in args if not a.startswith("-")]
        return _searched(os.path.basename(rest[0]), rest[1:]) if rest else []
    if prog == "git" and args[:1] == ["grep"]:
        prog, args = "grep", args[1:]
    if prog in ("grep", "egrep", "fgrep", "rg", "ag", "ack"):
        patterns, rest, skip = [], [], ""
        for a in args:
            if skip:
                (patterns if skip == "-e" else []).append(a)
                skip = ""
            elif a in ("-e", "--regexp"):
                skip = "-e"
            elif a in ("-A", "-B", "-C", "-m", "-g", "-t", "--glob", "--type", "--include", "--exclude", "-f"):
                skip = a
            elif not a.startswith("-"):
                rest.append(a)
        if not patterns and rest:
            patterns, rest = [rest[0]], rest[1:]
        scope = " ".join(r for r in rest if r not in (".", "./"))
        out = []
        for pattern in patterns:
            # `def total\|class Cart`, `(foo|bar)`, `\bname\b`: the words of an alternation, its regex syntax dropped
            for alt in re.split(r"\\\||\|", pattern):
                names = [w for w in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", alt) if w not in GREP_NOISE and len(w) > 2]
                if names:
                    out.append(" ".join(names[:4]) + (f" in {scope}" if scope else ""))
        return out
    if prog == "find":
        names = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-name", "-iname", "-path")]
        return [n.strip("*").removeprefix(".") for n in names if n.strip("*.")]
    return []


# Words of a grep's pattern that are its syntax, not what it looks for
GREP_NOISE = {"def", "class", "function", "func", "import", "from", "return", "self", "async", "const", "let", "var"}


def read_whole(root: Path, command: str) -> list[tuple[str, int, int]]:
    """The files a reading command prints whole (`cat a.py b.py`, with nothing after it that cuts), as places the
    thread now shows: System 1 does not open them again on its own."""
    try:
        words = shlex.split(command, comments=True)
    except ValueError:
        return []
    if not words or os.path.basename(words[0]) != "cat" or any(w in ("|", ";", "&&", "||", ">", ">>") for w in words):
        return []
    out = []
    for raw in words[1:]:
        if raw.startswith("-") or (path := resolve(root, raw)) is None:
            continue
        if (lines := _lines(root, path)) is not None:
            out.append((path, 1, max(len(lines), 1)))
    return out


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
    names_only: bool = False,
) -> Looked:
    """What System 2 asked to see, found and opened. `find`: the walk of the project's tree, for a line of words
    (question, scope, budget); it answers None when no walk can run, and the search by keywords runs instead.
    `names_only`: what names a definition is opened, and nothing is searched (a held grep's patterns)."""
    started = time.monotonic()
    out = Looked()
    for line in [x.strip() for x in what.splitlines() if x.strip()][:REQUESTS]:
        await _one(root, line, s1, budget, out, find, names_only)
    kept: list[Part] = []
    for part in out.parts:  # one place asked for twice, or found by two lines
        if not any(k.path == part.path and k.start <= part.start and part.end <= k.end for k in kept):
            kept.append(part)
    out.parts = kept
    for part in out.parts:
        seen.add(part.path, part.start, part.end)
    out.seconds = time.monotonic() - started
    return out


async def follow(root: Path, text: str, s1: System1 | None, seen: Seen, state: str, budget: int = BUDGET) -> Looked:
    """System 1's own look: the code a failed command's output points at and the thread does not show yet, and one
    step further, what the last line it points at calls (a failing assertion sits in the test; the fault is in what
    it called). A couple of places that fit the budget are opened as they are; among more, System 1 judges which the
    next step needs."""
    started = time.monotonic()
    out = Looked()
    parts: list[Part] = []
    named = pointers(text, root)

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
            for score, part in (await _scored(root, called, []))[:3]:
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
    used = 0
    for part in parts:
        if used + len(part.text) > budget and out.parts:
            out.also.append(f"{part.path}:{part.start}-{part.end} {part.name}")
            continue
        out.parts.append(part)
        used += len(part.text)
        seen.add(part.path, part.start, part.end)
    out.seconds = time.monotonic() - started
    return out
