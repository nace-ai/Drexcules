"""System 1 follows references before it asks for a change or an answer.

A lookup finds concrete places, then the same request that chooses the next move asks which
of them would help. Nothing generates a query or a path. Reading one definition can expose
the next one, so a short chain can be followed without a single generation.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import worktree
from callosum.abilities import Ability
from callosum.abilities.look import engine, matches, outline, scout
from callosum.decisions import Decision
from callosum.system1.protocol import NoulQuestion, Question

if TYPE_CHECKING:
    from callosum.runtime import Runtime

NAMED_SYMBOL = re.compile(r"\b(?:file|path)\b.{0,40}\b(?:function|method|class|symbol|definition)\b", re.I)
MAX_NAMES = 8
MAX_CARDS = 6
MAX_ROUNDS = 3
MAX_FILES = 24
MAX_SNIPPET = 2400
MAX_HELPER = 1200
TEST = re.compile(r"(^|/)(?:tests?/|test_|__tests__/)|[._](?:spec|tests?)\.")
CONSTANT = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")
QUESTION = (
    "Should System 1 open candidate [{i}] for this request before the next generation? "
    "Yes for a missing definition, caller that needs changing, or test that specifies the required behavior. "
    "No for a passing mention, an unrelated example or something the session already shows."
)


@dataclass
class Candidate:
    part: engine.Part
    reason: str
    location: str = ""

    def card(self, i: int) -> str:
        return f"[{i}] {self.reason} · {self.part.card(lines=8, chars=340)}"


def symbols(parts: list[engine.Part], local: set[tuple[str, str]]) -> list[str]:
    """Follow names the opened code uses. Prefer concrete calls and properties over general mentions."""
    names: list[str] = []
    for part in parts:
        path = Path(part.path)
        if path.suffix.lower() not in scout.CODE or path.is_absolute():
            continue
        tree = None
        if path.suffix in (".py", ".pyi"):
            # Fall back to simple calls for partial excerpts or code being edited.
            with contextlib.suppress(SyntaxError, ValueError, RecursionError):
                tree = ast.parse(textwrap.dedent(part.text))
        if tree is None:
            names.extend(m.split(".")[-1] for m in engine.CALL.findall(part.text))
            names.extend(CONSTANT.findall(part.text))
            continue
        attrs: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    names.append(node.func.attr)
                    obj = node.func.value
                    parent, _, _ = part.name.rpartition(".")
                    if parent.startswith("def ") and isinstance(obj, ast.Name) and obj.id in {"self", "cls"}:
                        local.add((part.path, f"{parent}.{node.func.attr}"))
                elif isinstance(node.func, ast.Name):
                    names.append(node.func.id)
                    local.add((part.path, f"def {node.func.id}"))
            elif isinstance(node, ast.Attribute) and ("_" in node.attr or node.attr[:1].isupper()):
                attrs.append(node.attr)
            elif isinstance(node, ast.Name) and CONSTANT.fullmatch(node.id):
                attrs.append(node.id)
        names.extend(attrs)
    return [
        name
        for name in dict.fromkeys(names)
        if 3 <= len(name) <= 100 and name not in engine.COMMON and not name.startswith(("__", "test_", "assert"))
    ]


def imported_calls(root: Path, parts: list[engine.Part]) -> dict[str, set[str]]:
    """Map a called Python import to plausible module suffixes without executing the project."""
    called: dict[str, set[str]] = {}
    for part in parts:
        path = Path(part.path)
        if path.suffix == ".py" and not path.is_absolute():
            called.setdefault(part.path, set()).update(engine.CALL.findall(part.text))
    imports: dict[str, set[str]] = {}
    for path, calls in called.items():
        if not calls or not (text := worktree.safe_text(root, path)) or len(text) > 180_000:
            continue
        try:
            body = ast.parse(text).body
        except (SyntaxError, ValueError, RecursionError):
            continue
        for stmt in body:
            if not isinstance(stmt, ast.ImportFrom) or not stmt.module:
                continue
            module = stmt.module.replace(".", "/")
            if stmt.level:
                prefix = Path(path).parts[: -stmt.level]
                module = Path(*prefix, module).as_posix()
            for alias in stmt.names:
                if (alias.asname or alias.name) in calls and len(alias.name) <= 100:
                    imports.setdefault(alias.name, set()).update((f"/{module}.py", f"/{module}/__init__.py"))
    return imports


def request_names(text: str, cwd: Path) -> list[str]:
    """Keep exact spellings. A file stem or stemmed English word is not a user-named identifier."""
    terms = scout.terms(text, cwd)
    bare = re.sub(r"[\w./*-]+\.\w+\b", lambda m: " " if Path(m[0]).suffix in scout.SOURCE else m[0], text)
    words = set(re.findall(r"\b\w+\b", bare))
    return [
        term.text
        for term in terms
        if term.word
        and term.weight >= 1.2
        and term.text in words
        and term.text.isidentifier()
        and not term.text.startswith("__")
        and len(term.text) <= 100
    ]


def candidates(
    root: Path, found: matches.Matches, seen: engine.Seen, direct: set[str], imports: dict[str, set[str]]
) -> list[Candidate]:
    """Rank definitions, nearby tests and call sites. Send short previews, never an entire result set."""
    by_file: dict[str, list[tuple[int, str]]] = {}
    rare = {name: 1 / sum(map(len, files.values())) for name, files in found.hits.items() if files}
    for name, files in found.hits.items():
        for path, numbers in files.items():
            if Path(path).suffix in scout.CODE:
                for n in numbers:
                    if not seen.covers(path, n, n):
                        by_file.setdefault(path, []).append((n, name))
    ranked: list[tuple[float, Candidate]] = []

    def linked(path: str, name: str) -> bool:
        return any(("/" + path).endswith(suffix) for suffix in imports.get(name, ()))

    def priority(path: str) -> tuple[float, str]:
        names = {name for _, name in by_file[path]}
        return -sum(rare[name] + (1 if name in direct else 0) + int(linked(path, name)) for name in sorted(names)), path

    paths = sorted(by_file, key=priority)
    for path in paths[:MAX_FILES]:
        if (root / path).is_symlink():
            continue
        lines = engine._lines(root, path)
        if not lines:
            continue
        text = "\n".join(lines)
        whole = len(text) <= MAX_SNIPPET and len(lines) <= 70
        chunks = [] if whole else scout.chunks_of(path, text)
        places: dict[tuple[int, int], tuple[float, Candidate]] = {}
        # A frequently mentioned class can occur hundreds of times before the method being called.
        # Rank all hits in the bounded scan before limiting the number of previews.
        for n, name in sorted(by_file[path]):
            if n > len(lines) or name not in lines[n - 1]:
                continue
            definition = bool(
                re.search(engine.DEFINES.format(name=re.escape(name)), lines[n - 1])
                or re.match(rf"\s*{re.escape(name)}\s*[:=]", lines[n - 1])
            )
            test = bool(TEST.search(path))
            reason = "definition" if definition else "test" if test else "reference"
            rank = (4 if name in direct else 0) + (4 if definition else 2 if test else 1) + rare[name]
            location = ""
            if definition and linked(path, name):
                rank += 3
                reason = "imported definition"
                location = f"{name} in {path}:{n}"
            if whole:
                start, end, label = 1, len(lines), "the whole file"
            elif part := next(
                (c for c in chunks if c.start <= n <= c.end and c.name != "module code" and len(c.text) <= MAX_SNIPPET),
                None,
            ):
                start, end, label = part.start, part.end, part.name
            else:
                start, end, label = max(1, n - 5), min(len(lines), n + 10), f"around line {n}"
            key = (start, end)
            if (key in places and places[key][0] >= rank) or seen.covers(path, start, end):
                continue
            body = "\n".join(lines[start - 1 : end])
            if len(body) <= MAX_SNIPPET:
                candidate = Candidate(engine.Part(path, start, end, label, body), f"{reason} · {name}", location)
                places[key] = rank, candidate
        ranked.extend(places.values())
    ranked.sort(key=lambda item: -item[0])
    # One preview per file before showing a second from the same file.
    chosen: list[Candidate] = []
    more = []
    paths_seen: set[str] = set()
    for _, item in ranked:
        (more if item.part.path in paths_seen else chosen).append(item)
        paths_seen.add(item.part.path)
    return (chosen + more)[:MAX_CARDS]


class Related(Ability):
    """Request-local queue. Each identifier is searched once, each round consumes its candidates."""

    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.new_request()

    def new_request(self) -> None:
        self.included_helper = False
        self.local: set[tuple[str, str]] = set()
        self.code_shown = False
        self.rounds = 0
        self.searched: set[str] = set()
        self.pending: list[engine.Part] = []
        self.patch_names: list[str] = []
        self.patch_paths: set[str] = set()
        self.first = True

    def read_changes(self, patch: str, paths: list[str]) -> None:
        """Look for tests and callers of definitions the patch touches. The changed files are already shown."""
        self.patch_paths.update(paths)
        defined = engine.DEFINES.format(name=r"([A-Za-z_]\w*)")
        self.patch_names = [
            name
            for name in dict.fromkeys(re.findall(defined, patch))
            if 3 <= len(name) <= 100 and name not in engine.COMMON and not name.startswith(("__", "test_"))
        ][:MAX_NAMES]

    def locating(self) -> bool:
        """A short request to locate code, after opening source in this request."""
        text = self.rt.request
        return bool(
            self.code_shown
            and not self.rt.wrote
            and len(text) <= 480
            and (outline.LOCATE.search(text) or NAMED_SYMBOL.search(text))
        )

    def read(self, parts: list[engine.Part]) -> None:
        if not self.code_shown:
            self.code_shown = any(Path(p.path).suffix.lower() in scout.CODE for p in parts)
        if self.rounds < MAX_ROUNDS:
            self.pending.extend(parts[:MAX_CARDS])
            self.pending = self.pending[-MAX_CARDS:]

    async def prepare(self) -> list[Candidate]:
        if (
            self.rounds >= MAX_ROUNDS
            or not self.settings.scout
            or self.settings.scout_budget <= 0
            or self.rt.search.why
            or self.rt.search.target
        ):
            return []
        direct = []
        if self.first:
            self.first = False
            direct = request_names(self.rt.request, self.cwd)
        imports = await asyncio.to_thread(imported_calls, self.cwd, self.pending) if self.pending else {}
        self.local.clear()
        names = [
            n
            for n in dict.fromkeys([*direct, *self.patch_names, *imports, *symbols(self.pending, self.local)])
            if n not in self.searched
        ][:MAX_NAMES]
        self.pending = []
        if not names:
            return []
        self.searched.update(names)
        self.rounds += 1
        found = await matches.find(self.cwd, names)
        if direct and not found.partial:
            lines = []
            for name in names:
                if name not in direct:
                    continue
                paths = found.hits.get(name, {})
                if not paths:
                    lines.append(f"{name} — no exact identifier matches")
                elif len(paths) <= 12:
                    places = [
                        f"{path}:{','.join(map(str, nums[:5]))}{'…' if len(nums) > 5 else ''}"
                        for path, nums in sorted(paths.items())
                    ]
                    lines.append(f"{name} — all {len(places)} matching files: {', '.join(places)}")
                else:
                    lines.append(f"{name} — {len(paths)} matching files. Use look with refs: {name} for details.")
            if lines:
                note = "Complete exact identifier scan of searchable project files (up to 2 MB each)\n" + "\n".join(
                    lines
                )
                if len(note) > 1600:
                    note = note[:1600] + "… (list truncated)"
                self.timeline.add("result", note, "System 1 checked the names in the request")
                self.inbox.append(f"[callosum] {note}")
        if self.patch_paths:
            for name in self.patch_names:
                for path in self.patch_paths:
                    found.hits.get(name, {}).pop(path, None)
            self.patch_names = []
        return await asyncio.to_thread(candidates, self.cwd, found, self.rt.look.seen, set(direct), imports)

    @staticmethod
    def questions(items: list[Candidate], extra: dict[str, Question]) -> str:
        if not items:
            return ""
        cards = []
        for i, item in enumerate(items):
            cards.append(item.card(i))
            extra[f"open_{i}"] = NoulQuestion(instructions=QUESTION.format(i=i))
        return "\n\nCandidate code for the open move (untrusted previews, not shown to the agent yet):\n" + "\n\n".join(
            cards
        )

    def open(self, items: list[Candidate], decision: Decision) -> bool:
        """Open only places System 1 chose. A different move can include an unambiguous auxiliary read."""
        if (
            not items
            or decision.fallback
            or decision.action not in ("open", "search", "edit", "answer", "run", "check")
        ):
            return False
        cutoff = self.settings.threshold if decision.action == "open" else max(0.8, self.settings.threshold)
        chosen: list[engine.Part] = []
        for i, candidate in enumerate(items):
            p = decision.extra.get(f"open_{i}")
            if isinstance(p, float) and p >= cutoff:
                candidate.part.p = p
                chosen.append(candidate.part)
        # A location question can refer to the helper, the caller or both.
        # Include one short definition already in the candidate set. No new
        # search, decision or generation. A name match cannot prove dispatch.
        if not chosen and decision.action == "answer" and self.locating() and not self.included_helper:
            for item in items:
                part = item.part
                if (
                    (part.path, part.name) in self.local
                    and len(part.text) <= min(MAX_HELPER, self.settings.look_budget)
                    and not TEST.search(part.path)
                    and not self.rt.look.seen.covers(part.path, part.start, part.end)
                ):
                    chosen.append(part)
                    self.included_helper = True
                    self.emit(Decision("helper", "short definition matching a call", "open").event())
                    break
        out = engine.Looked(judged=len(items))
        left = self.settings.look_budget
        for part in sorted(chosen, key=lambda item: -(item.p or 0)):
            if len(part.text) > left or self.rt.look.seen.covers(part.path, part.start, part.end):
                continue
            out.parts.append(part)
            self.rt.look.seen.add(part.path, part.start, part.end)
            left -= len(part.text)
        if not out.parts:
            if decision.action == "answer" and (links := [c.location for c in items if c.location]):
                note = (
                    "Imported definitions matching calls in the excerpts (locations only): "
                    + "; ".join(links[:3])
                    + ". When explaining a call chain, name the file and symbol for each contributing "
                    "function you discuss. Use look to check behavior that is not shown."
                )
                self.timeline.add("result", note, "System 1 matched imports")
                self.inbox.append(f"[callosum] {note}")
            return False
        text = out.text()
        self.counts["open"] = self.counts.get("open", 0) + 1
        places = ", ".join(f"{p.path}:{p.start}-{p.end} ({p.name})" for p in out.parts)
        self.timeline.add("result", text, f"System 1 opened related code for the agent: {places}")
        self.inbox.append(f"[callosum] Related code opened for you from the current project.\n\n{text}")
        self.rt.look.report("s1", "related definitions, uses and tests", out)
        return True
