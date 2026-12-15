"""Find implementation sites from the user's request without a generated query.

Combine term rarity with BM25 over names and source. System 1 judges short previews
in batches of twelve. A strong definition can settle the first search in one batch.
When the decision model is unavailable the deterministic ranking still works.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import math
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from callosum.abilities.look import outline
from callosum.environment import git_executable, process_env
from callosum.secret_files import secret
from callosum.system1.client import System1
from callosum.system1.protocol import NoulAnswer, NoulQuestion, Question

SOURCE = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".rb",
    ".php",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".cs",
    ".swift",
    ".scala",
    ".sh",
    ".lua",
    ".ex",
    ".exs",
    ".vue",
    ".svelte",
    ".sql",
    ".toml",
    ".cfg",
    ".ini",
    ".yaml",
    ".yml",
    ".json",
    ".md",
    ".rst",
    ".txt",
    ".html",
    ".css",
}
CODE = SOURCE - {".md", ".rst", ".txt", ".json", ".yaml", ".yml", ".toml", ".cfg", ".ini"}
# Names too common in code to point anywhere.
STOP = set(
    """self cls none true false return import from class def print object value values data test tests name type list
    dict str int float bool len args kwargs result results self.assert assert error errors exception raise with else
    elif for while try except finally lambda yield pass break continue global the and this that file files path
    line lines code issue example examples python should would could get set add new old use used using call
    called problem expected actual output input default option options case cases instance instances method methods
    function functions field fields model models version""".split()  # noqa: SIM905
)
ENGLISH = set(
    """about above after again against also another any because been before being below between both but can cannot
    could did does doing done down during each either else even every few from further had has have having here how
    into its itself just like make many more most much must need needs not now off once only other our out over own
    same should since some such than that their them then there these they thing things this those through too
    under until upon very want was were what when where which while who whom why will with within without would
    your yours tell show give find explain point know works work working happen happens please""".split()  # noqa: SIM905
)
MAX_TERMS = 24
MAX_FILES = 24
# Two batches of twelve at most. The short preview is only for ranking.
JUDGED = 24
# BM25's rank counts half the keywords' in the fusion. The right part among the first 24, for a question in plain
# words: 58% with the keywords alone, 69% with BM25 at this weight or at 1. For a SWE-bench issue: 75% alone, 75% at
# this weight, 65% at 1 (an issue is long, and BM25 takes every word of it for a vote). On 40 issues never tuned on,
# 70% with and without. dev/scout_bench/pool.py, 17 Nov 2026.
BM25_WEIGHT = 0.5
RRF = 60
PER_STATE = 12
CLEAR_DEFINITION = 0.95
CARD_CHARS = 360
CHUNK_LINES = 120  # a longer definition is cut into windows of this many lines
BUDGET_CHARS = 7_000  # the code that goes to System 2
MIN_P = 0.5  # of parts System 1 gives less, System 2 gets the place only
MAX_SHOWN = 8
TASK_CHARS = 2500

QUESTION = "Does [{id}] define, implement or state the task's subject, or need changing for it? No for a mere use, mention or test."


@dataclass
class Term:
    text: str
    weight: float
    word: bool  # an identifier: matched as a whole word
    plain: bool = False  # an ordinary word of the request: matched in any case, as part of a name too

    def found_in(self, text: str) -> bool:
        return self.text in (text.lower() if self.plain else text)


@dataclass
class Chunk:
    path: str
    start: int  # 1-based, inclusive
    end: int
    name: str
    text: str
    lexical: float = 0.0
    p: float | None = None  # System 1's judgment

    @property
    def score(self) -> float:
        return self.p if self.p is not None else 0.0


@dataclass
class Scouted:
    chunks: list[Chunk] = field(default_factory=list)  # shown to System 2, best first
    also: list[Chunk] = field(default_factory=list)  # judged likely, not shown
    full: int = 0  # how many of the chunks are shown in full; the rest by place only (0: all in full)
    method: str = "keywords"
    judged: int = 0
    files: int = 0
    terms: list[str] = field(default_factory=list)
    seconds: float = 0.0
    s1_seconds: float = 0.0
    s1_failed: bool = False
    ranked_files: list[str] = field(default_factory=list)  # for diagnostics: the files cut into chunks
    pool: list[Chunk] = field(default_factory=list)  # and the chunks judged

    def digest(self) -> str:
        """What System 2 reads before it starts, in the `read` tool's format."""
        if not self.chunks:
            return ""
        shown = self.chunks[: self.full] if self.full else self.chunks
        places = [*self.chunks[len(shown) :], *self.also]
        parts = [
            f"[callosum · System 1 read the code first] It judged {self.judged} parts of {self.files} files. Most "
            "likely involved, best first, as the files are now:"
        ]
        for c in shown:
            parts.append(f"{c.path} lines {c.start}-{c.end} ({c.name}; System 1: {c.score:.2f})\n{c.text}")
        if places:
            parts.append(
                "Also possibly involved: "
                + "; ".join(f"{c.path}:{c.start}-{c.end} {c.name} ({c.score:.2f})" for c in places)
            )
        parts.append("Work from these; call look only for what they do not show.")
        return "\n\n".join(parts)


# In a templated request, environment instructions and examples can swamp the
# actual issue. Restrict only the retrieval query. The full instructions remain
# in the shared history and are used by the controller and generator.
_SUBJECT = re.compile(
    r"^[\t ]*<(/?)((?:\w+[-_])?(?:description|issue|problem|request|task|requirements?))>[\t ]*\r?$", re.I | re.M
)


def subject(task: str) -> str:
    if len(task) < 200:
        return task
    markers = _SUBJECT.finditer(task)
    start, end = next(markers, None), next(markers, None)
    if not start or start[1] or not end or not end[1] or start[2].lower() != end[2].lower() or next(markers, None):
        return task
    body = task[start.end() : end.start()].strip()
    return body if len(body) > 60 else task


def terms(task: str, root: Path | None = None) -> list[Term]:
    """The names a task points at, weighted by how surely they are code."""
    found: dict[str, Term] = {}
    if root is not None:
        task = task.replace(str(root), " ")
    task = re.sub(r"</?[a-z_]+>", " ", task)  # markup around the task (<pr_description>) names nothing in the code
    for m in re.finditer(r"https?://\S+", task):  # a link to a file of the repository names that file
        if blob := re.search(r"/(?:blob|tree)/[^/\s]+/([\w./-]+\.\w+)", m[0]):
            found[blob[1]] = Term(blob[1], 3.0, word=False)
    task = re.sub(r"https?://\S+|www\.\S+", " ", task)

    def add(text: str, weight: float, word: bool = True) -> None:
        text = text.strip()
        if len(text) < 3 or text.lower() in STOP or text.isdigit():
            return
        old = found.get(text)
        if old is None or old.weight < weight:
            found[text] = Term(text, weight, word)

    code = " ".join(re.findall(r"`([^`\n]{1,200})`", task)) + " " + " ".join(re.findall(r"```.*?```", task, re.S))
    for m in re.finditer(r'File "([^"]+)", line \d+, in (\w+)', task):
        add(Path(m[1]).name, 3.0, word=False)
        add(m[2], 2.5)
    for m in re.finditer(r"[\w./-]+\.(?:py|js|ts|tsx|go|rs|java|rb|c|h|cpp|rst|txt|cfg|toml|html)\b", task):
        if "/" in m[0] or not m[0].startswith("filename"):
            add(m[0].lstrip("./"), 3.0, word=False)
    for m in re.finditer(r"\b[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)+\b", task):  # dotted: a.b.c
        bits = m[0].split(".")
        if all(b.isidentifier() for b in bits) and not re.search(r"\.(py|com|org|io|html|txt)$", m[0]):
            for b in bits[:-1]:
                add(b, 1.0)
            add(bits[-1], 2.0)
    for word in dict.fromkeys(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b", task)):
        inside = word in code
        camel = re.search(r"[a-z][A-Z]|[A-Z]{2}[a-z]", word) and not word.isupper()
        if camel or "_" in word.strip("_") or word.startswith("__"):
            add(word, 2.5 if inside else 2.0)
        elif inside and word.lower() not in STOP:
            add(word, 1.2)
    for m in re.finditer(r"""(?<!\w)(["'])([^"'\n]{12,80})\1(?!\w)""", task):  # messages: a literal string search
        if " " in m[2] and not m[2].startswith(("http", "/")) and not re.search(r"[(){}=\[\]]", m[2]):
            add(m[2], 2.5, word=False)
    if len(found) < MAX_TERMS:  # a request in plain words: its rarer words point at the code too
        for word in re.findall(r"\b[A-Za-z][a-z]{3,}\b|\b[A-Z]{3,}\b", task):
            low = word.lower()
            if low in STOP or low in ENGLISH or any(low == t.text.lower() for t in found.values()):
                continue
            for suffix in ("ing", "ed", "es", "s"):  # a crude stem, as the code may say router for routers
                if low.endswith(suffix) and len(low) - len(suffix) >= 4:
                    low = low[: -len(suffix)]
                    break
            if low not in found:
                found[low] = Term(low, 1.2 if word.isupper() else 0.6, word=False, plain=True)
    ranked = sorted(found.values(), key=lambda t: -t.weight)
    return ranked[:MAX_TERMS]


async def _run(*argv: str, cwd: Path) -> str:
    try:
        if argv[0] == "git":
            argv = (git_executable(), *argv[1:])
        proc = await asyncio.create_subprocess_exec(
            *argv,
            env=process_env(),
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except FileNotFoundError:
        # a task container with neither ripgrep nor git: no output, as from an empty search, so plain grep takes over
        # (Terminal-Bench, 14 Nov 2026: the scout died on the missing git in every run in the task container)
        return ""
    try:
        out, _ = await proc.communicate()
    except asyncio.CancelledError:  # the scout's time ran out: the search must not go on alone (it ran for minutes)
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        raise
    return out.decode(errors="replace")


RG = shutil.which("rg")
GREPS = 8  # per-term greps at once, without ripgrep: each is multithreaded, and parallel ones wait on each other


async def _hits(root: Path, ts: list[Term], word: bool, plain: bool = False) -> dict[str, dict[str, int]]:
    """For each term, the files holding it and how often. Ripgrep finds every term in one pass (`--only-matching`
    names the term of each hit), in a tenth of a second on large trees; `git grep -o` with many terms took up to 20 s,
    so without ripgrep each term gets its own counting grep."""
    if not ts:
        return {}
    counts: dict[str, dict[str, int]] = {}
    if RG:
        argv = [
            RG,
            "--no-config",
            "--no-ignore-parent",  # the project's own ignore files, not those of a folder it sits in
            "-o",
            "-F",
            "--null",
            "--no-heading",
            "--max-filesize",
            "2M",
            *(["-w"] if word else ["-i"] if plain else []),
        ]
        # the folder named outright: given none, ripgrep reads stdin whenever it is not a terminal (a headless run)
        out = await _run(*argv, *[x for t in ts for x in ("-e", t.text)], ".", cwd=root)
        for line in out.splitlines():
            path, _, match = line.partition("\0")
            path = path.removeprefix("./")
            match = match.lower() if plain else match
            if match and Path(path).suffix in SOURCE:
                per = counts.setdefault(match, {})
                per[path] = per.get(path, 0) + 1
        return counts
    git = bool((await _run("git", "rev-parse", "--git-dir", cwd=root)).strip())
    gate = asyncio.Semaphore(GREPS)

    async def count(t: Term) -> None:
        flags = ["-c", "-I", "-F", *(["-w"] if word else ["-i"] if plain else []), "-e", t.text]
        async with gate:
            if git:
                out = await _run("git", "grep", *flags, cwd=root)
            else:
                out = await _run(
                    "grep", "-r", *flags, "--exclude-dir=.git", "--exclude-dir=node_modules", ".", cwd=root
                )
        for line in out.splitlines():
            path, _, n = line.rpartition(":")
            path = path.removeprefix("./")
            if n.isdigit() and int(n) > 0 and Path(path).suffix in SOURCE:
                counts.setdefault(t.text, {})[path] = int(n)

    await asyncio.gather(*(count(t) for t in ts))
    return counts


def _resolve(text: str, listed: list[str]) -> list[str]:
    """The repository files a path in the task means: the longest suffix of it that names a few files."""
    parts = [p for p in text.strip("/").split("/") if p not in ("", ".")]
    for k in range(len(parts)):
        suffix = "/".join(parts[k:])
        found = [p for p in listed if p == suffix or p.endswith("/" + suffix)]
        if found and (k < len(parts) - 1 or len(found) <= 3):
            return found[:3]
    return []


def _kind(path: str) -> float:
    """How likely a file is the place of a task's work, before reading it: code over docs, code over its tests."""
    name = Path(path).name
    if ".min." in name or name.startswith("jquery"):
        return 0.0
    weight = 1.0 if Path(path).suffix in CODE else 0.3
    if re.search(r"(^|/)(tests?|testing)/|(^|/)test_|_tests?\.\w+$|conftest", path):
        weight *= 0.5
    return weight


def chunks_of(path: str, text: str) -> list[Chunk]:
    """Split a snapshot by definition, keeping windows over gaps and unrecognized languages."""
    lines = text.splitlines()
    spans: list[tuple[int, int, str]] = []
    if path.endswith((".py", ".pyi")):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            tree = None
        if tree is not None:

            def visit(nodes: list[ast.stmt], prefix: str) -> None:
                for node in nodes:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                        end = node.end_lineno or node.lineno
                        name = f"{prefix}{node.name}"
                        if isinstance(node, ast.ClassDef):
                            inner = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                            if inner and end - start > CHUNK_LINES // 2:
                                # the class's own lines up to its first method, then each method
                                spans.append((start, max(start, inner[0].lineno - 1), f"class {name}"))
                                visit(node.body, f"{name}.")
                                continue
                            spans.append((start, end, f"class {name}"))
                        else:
                            spans.append((start, end, f"def {name}"))

            visit(tree.body, "")
    else:
        # Keep imports, constants and other gaps in our own windows. Smallest scope first so a
        # lookup by line or name inside a class returns its method instead of the enclosing class.
        from callosum.abilities.search.locate.symbols import definitions

        for c in definitions(Path(path).suffix.lower(), text, lines):
            if c.kind != "window":
                spans.append((c.start, c.end, f"{c.kind} {c.key}"))
        spans.sort(key=lambda item: (item[1] - item[0], item[0]))
    covered = set()
    for s, e, _ in spans:
        covered.update(range(s, e + 1))
    out: list[Chunk] = []
    for s, e, name in spans:
        for w in range(s, e + 1, CHUNK_LINES):
            we = min(e, w + CHUNK_LINES - 1)
            out.append(Chunk(path, w, we, name if w == s else f"{name} (cont.)", "\n".join(lines[w - 1 : we])))
    # module-level code (or a whole non-Python file) in windows of the gaps
    run: list[int] = []
    for n in range(1, len(lines) + 2):
        if n <= len(lines) and n not in covered and len(run) < CHUNK_LINES // 2:
            run.append(n)
            continue
        body = "\n".join(lines[run[0] - 1 : run[-1]]) if run else ""
        if body.strip():
            out.append(Chunk(path, run[0], run[-1], "module code", body))
        run = [n] if n <= len(lines) and n not in covered else []
    return out


def _lexical(chunk: Chunk, weights: dict[str, float], ts: list[Term]) -> float:
    score = 0.0
    for t in ts:
        w = weights.get(t.text)
        if w is None:
            continue
        if t.found_in(chunk.name):  # a method of a class the task names, or the definition itself
            score += 1.5 * w
        if not t.found_in(chunk.text):
            continue
        defines = re.search(rf"(?:def|class)\s+{re.escape(t.text)}\b|^\s*{re.escape(t.text)}\s*=", chunk.text, re.M)
        score += w * (2.0 if defines else 1.0)
    return score


_SUBWORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def tokens(text: str) -> list[str]:
    """Text as BM25 counts it: the words its names are made of (`extract_text_tool_calls` and `ToolCall` both hold
    tool and call), in lower case, stemmed as `terms` stems a request's plain words. The words of ENGLISH are left
    out; any other common word (`the`, `self`) BM25 weighs down itself, being in every part."""
    out = []
    for word in _SUBWORD.findall(text):
        low = word.lower()
        if len(low) < 2 or low in ENGLISH or low.isdigit():
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if low.endswith(suffix) and len(low) - len(suffix) >= 4:
                low = low[: -len(suffix)]
                break
        out.append(low)
    return out


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> list[float]:
    """Okapi BM25 of each document for the query's distinct words. The documents are the collection: a word they
    all hold tells them apart no more than `the` does."""
    n = len(docs)
    average = sum(len(d) for d in docs) / max(n, 1) or 1.0
    df: dict[str, int] = {}
    for d in docs:
        for t in set(d):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in set(query) if t in df}
    scores = []
    for d in docs:
        tf: dict[str, int] = {}
        for t in d:
            if t in idf:
                tf[t] = tf.get(t, 0) + 1
        norm = k1 * (1 - b + b * len(d) / average)
        scores.append(sum(idf[t] * f * (k1 + 1) / (f + norm) for t, f in tf.items()))
    return scores


def _widened(root: Path, chunks: list[Chunk], pad: int) -> list[Chunk]:
    """The parts with the lines around them: the best part with `pad` lines before and after, and parts of one file
    that lie within `pad` lines of each other as one stretch. With the right file in front of it, System 2 spent its
    first step reading exactly those lines in 19 of 40 runs (Sonnet, 15 Nov 2026: the method between two that
    matched, the helper just above); a step costs more than the lines do."""
    if not chunks:
        return chunks
    best = max(chunks, key=lambda c: c.score)
    spans: dict[str, list[list]] = {}
    for c in sorted(chunks, key=lambda c: (c.path, c.start)):
        start, end = (c.start - pad, c.end + pad) if c is best else (c.start, c.end)
        runs = spans.setdefault(c.path, [])
        if runs and start - runs[-1][1] <= pad:
            runs[-1][1] = max(runs[-1][1], end)
            runs[-1][2] = max(runs[-1][2], c.score)
            runs[-1][3] = runs[-1][3] if c.name in runs[-1][3] else f"{runs[-1][3]}, {c.name}"
        else:
            runs.append([start, end, c.score, c.name, c.lexical])
    out = []
    for path, runs in spans.items():
        try:
            lines = (root / path).read_text(errors="replace").splitlines()
        except OSError:
            return chunks
        for start, end, score, name, lexical in runs:
            start, end = max(start, 1), min(end, len(lines))
            out.append(Chunk(path, start, end, name, "\n".join(lines[start - 1 : end]), lexical, score))
    return sorted(out, key=lambda c: -c.score)


def preview(text: str, ts: list[Term]) -> str:
    """Show the signature plus matching lines and their neighbors, in source order.

    Strip indentation only in this decision card. The shared evidence uses the original chunk.
    """
    lines = [s.strip() for s in text.splitlines()]
    short = "\n".join(filter(None, lines))
    if len(short) <= CARD_CHARS:
        return short
    ranked = sorted(
        (
            (sum(t.weight * (2 if t.word else 1) for t in ts if t.found_in(line)), i)
            for i, line in enumerate(lines)
            if line
        ),
        key=lambda pair: -pair[0],
    )
    chosen: dict[int, str] = {}
    left = CARD_CHARS

    def take(i: int) -> None:
        nonlocal left
        if i in chosen or not 0 <= i < len(lines) or not lines[i]:
            return
        line = lines[i]
        if len(line) > 180:
            pos = next(((line.lower() if t.plain else line).index(t.text) for t in ts if t.found_in(line)), 0)
            start = max(0, min(pos - 50, len(line) - 180))
            line = ("…" if start else "") + line[start : start + 180]
        if len(line) + 1 <= left:
            chosen[i] = line
            left -= len(line) + 1

    take(0)
    take(1)
    for score, i in ranked:
        if score:
            take(i)
    for _, i in ranked:
        for j in (i - 1, i, i + 1):
            take(j)
    out = []
    last = -1
    for i, line in sorted(chosen.items()):
        if i > last + 1:
            out.append("…")
        out.append(line)
        last = i
    return "\n".join(out)[:CARD_CHARS]


def _card(c: Chunk, ts: list[Term]) -> str:
    return f"{c.path} lines {c.start}-{c.end} ({c.name[:240]}):\n{preview(c.text, ts)}"


async def _shortlist(
    root: Path, ts: list[Term]
) -> tuple[dict[str, float], dict[str, float], dict[str, float], list[str]]:
    """Rank by the rarity of the task's terms and named paths."""
    git = (root / ".git").exists() or bool((await _run("git", "rev-parse", "--git-dir", cwd=root)).strip())
    listed = (await _run("git", "ls-files", cwd=root)).splitlines() if git else []
    words, literal, plain = await asyncio.gather(
        _hits(root, [t for t in ts if t.word], True),
        _hits(root, [t for t in ts if not t.word and not t.plain], False),
        _hits(root, [t for t in ts if t.plain], False, plain=True),
    )
    every = [(words if t.word else plain if t.plain else literal).get(t.text, {}) for t in ts]
    total = max(1, len(listed)) if git else 5000
    weights: dict[str, float] = {}
    files: dict[str, float] = {}
    for t, counts in zip(ts, every, strict=True):
        if not counts:
            continue
        idf = math.log(1 + total / len(counts))
        weights[t.text] = t.weight * idf
        for path, n in counts.items():
            files[path] = files.get(path, 0.0) + weights[t.text] * (1 + math.log(n))
    named: dict[str, float] = {}
    for t in ts:  # a file the task names outright, maybe by a longer path (a traceback's, another checkout's)
        if not t.word and not t.plain:
            for path in _resolve(t.text, listed or list(files)):
                files[path] = files.get(path, 0.0) + 10 * t.weight
                named[path] = t.weight
    for path in list(files):
        files[path] *= _kind(path)
    best = [p for p in sorted(files, key=lambda p: (-files[p], p)) if files[p] > 0 and not secret(p)][:MAX_FILES]
    return files, weights, named, best


def _allowed(root: Path, within: str) -> bool:
    try:
        full = (root / within).resolve()
        return not secret(within) and not secret(str(full)) and full.is_relative_to(root.resolve())
    except (RuntimeError, OSError, ValueError):
        return False


async def scout(
    root: Path,
    task: str,
    s1: System1 | None,
    budget_chars: int = BUDGET_CHARS,
    min_p: float | None = MIN_P,
    full: int = 0,
    pad: int = 0,
    question: str = QUESTION,  # what System 1 is asked of each part, and what the text it judges them against is
    lead: str = "Task",
    *,
    allowance: outline.Allowance | None = None,
    within: str | None = None,
    use_outlines: bool = True,
) -> Scouted:
    started = time.monotonic()
    result = Scouted()
    # An explicit follow-up can need an unseen alternative to a strong hit.
    # Reserve early stopping for the controller's initial bounded search.
    initial = use_outlines and question == QUESTION
    if initial:
        task = subject(task)
    ts = terms(task, root)
    result.terms = [t.text for t in ts]
    if not ts and not within:
        return result
    if allowance is None:
        allowance = outline.Allowance()
    if within:
        if not _allowed(root, within):
            return result
        files, weights, named, best = {within: 1.0}, {t.text: t.weight for t in ts}, {within: 1.0}, [within]
    else:
        files, weights, named, best = await _shortlist(root, ts)
        if use_outlines and not best and outline.LOCATE.search(task):
            # No shared vocabulary. A bounded sample can still answer in small projects.
            from itertools import islice

            from callosum.workspace.index import walk

            sample = [path for path, _ in islice(walk(root), 256) if Path(path).suffix in CODE]
            best = sorted(sample, key=lambda p: (-_kind(p), p))[:MAX_FILES]
            files = dict.fromkeys(best, 1.0)
    result.ranked_files = best
    result.files = len(best)
    pool: list[Chunk] = []
    for path in best:
        try:
            file = root / path
            if file.is_symlink() or not _allowed(root, path) or not file.is_file() or file.stat().st_size > 2_000_000:
                continue
            text = file.read_text(errors="replace")
        except OSError:
            continue
        if len(text) > 2_000_000:
            continue
        for c in chunks_of(path, text):
            c.lexical = _lexical(c, weights, ts) * (1 + 0.1 * math.log1p(files[path])) + named.get(path, 0.0)
            pool.append(c)
    source = pool.copy()
    pool.sort(key=lambda c: -c.lexical)
    # Two rankings of the parts, fused by rank (reciprocal rank fusion): the keywords' (which part defines or names a
    # term the request spells out) and BM25's over every word of the request, so a part can be found by the words
    # its names are made of. System 1 judges the first JUDGED of the fused order, as before.
    scores = bm25(tokens(task), [tokens(f"{c.name} {c.text}") for c in pool])
    fused = [(1 / (RRF + rank) if c.lexical > 0 else 0.0) for rank, c in enumerate(pool)]
    for rank, i in enumerate(sorted(range(len(pool)), key=lambda i: -scores[i])):
        if scores[i] > 0:
            fused[i] += BM25_WEIGHT / (RRF + rank)
    pool = [pool[i] for i in sorted(range(len(pool)), key=lambda i: -fused[i]) if fused[i] > 0]
    judged = pool[:JUDGED]
    s1_started = time.monotonic()
    locate = use_outlines and len(task) <= 480 and outline.LOCATE.search(task)
    if locate and s1 is not None:
        direct = await outline.select(task, source, s1, allowance, [])
        if direct and direct[0].score >= 0.4 and len(direct[0].text) + 80 <= budget_chars:
            result.method = "symbols"
            judged = direct
            min_p = 0.12
    if result.method == "keywords" and s1 is not None and judged and allowance.take():
        head = task if len(task) <= TASK_CHARS else task[: TASK_CHARS * 3 // 4] + "\n[...]\n" + task[-TASK_CHARS // 4 :]

        async def judge(batch: list[tuple[int, Chunk]]) -> None:
            cards = "\n\n".join(f"[{i}] {_card(c, ts)}" for i, c in batch)
            questions: dict[str, Question] = {
                str(i): NoulQuestion(instructions=question.format(id=i)) for i, _ in batch
            }
            asked = await s1.ask(f"{lead}:\n{head}\n\nCode from the repository:\n{cards}", questions)
            for i, c in batch:
                a = asked.answers.get(str(i))
                if isinstance(a, NoulAnswer):
                    c.p = a.noul

        numbered = list(enumerate(judged))
        first, second = numbered[:PER_STATE], numbered[PER_STATE:]
        if initial:
            await judge(first)
            clear = any(
                c.score >= CLEAR_DEFINITION and c.name != "module code" and not c.name.endswith("(cont.)")
                for _, c in first
            )
            if second and not clear and allowance.take():
                await judge(second)
            else:
                judged = judged[:PER_STATE]
        elif second and allowance.take():
            await asyncio.gather(judge(first), judge(second))
        else:
            await judge(first)
            judged = judged[:PER_STATE]
        result.s1_failed = all(c.p is None for c in judged)
        if use_outlines and not locate and not result.s1_failed and max(c.score for c in judged) < 0.9:
            more = await outline.select(task, source, s1, allowance, judged)
            if more:
                result.method = "keywords+symbols"
                judged += more
    if not judged:
        return result
    if all(c.p is None for c in judged):
        for rank, c in enumerate(judged):
            c.p = 0.5 * (1 - rank / len(judged))  # a stand-in from the fused order, shown as such
    result.pool = judged
    result.judged = len(judged)
    result.s1_seconds = time.monotonic() - s1_started
    ranked = sorted(judged, key=lambda c: (-c.score, -c.lexical))
    best_p = ranked[0].score
    used = 0
    result.full = full
    for c in ranked:
        if len(result.chunks) >= MAX_SHOWN or c.score < (max(0.15, best_p * 0.3) if min_p is None else min_p):
            break
        if full and len(result.chunks) >= full:  # shown by place only: no budget to fit
            result.chunks.append(c)
            continue
        size = len(c.text) + 80
        if used + size > budget_chars:
            if c.end - c.start > 40 and used + 2400 < budget_chars:  # a long one: its head
                limit = budget_chars - used - 80
                keep = c.text[: limit + 1].split("\n")[:-1][:40]
                if not keep:
                    continue
                c = Chunk(c.path, c.start, c.start + len(keep) - 1, c.name + " (head)", "\n".join(keep), c.lexical, c.p)
                size = len(c.text) + 80
            else:
                continue
        result.chunks.append(c)
        used += size
    shown = {(c.path, c.start) for c in result.chunks}
    result.also = [c for c in ranked if (c.path, c.start) not in shown and c.score >= 0.15][:8]
    if pad:
        whole = result.chunks[:full] if full else result.chunks
        wide = _widened(root, whole, pad)
        if sum(len(c.text) for c in wide) <= budget_chars:
            result.chunks, result.full = [*wide, *result.chunks[len(whole) :]], (len(wide) if full else 0)
    result.seconds = time.monotonic() - started
    return result
