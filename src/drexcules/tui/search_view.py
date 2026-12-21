"""Live and replayed System 1 tree walks in the Decisions view.

The default search uses a shortlist. An optional tree walk emits updates from
the index, including scores, paths and comparison votes. Merge these once
per update. Draw from the resulting state while the panel is visible.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from rich.cells import cell_len, set_cell_size
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.timer import Timer
from textual.widgets import Static

from drexcules.abilities.search.locate.search import GAP
from drexcules.abilities.search.locate.trace import PHASES, Phase, Ranked, SearchNode, SearchTrace, Vote
from drexcules.tui.overview import aligned
from drexcules.tui.theme import AMBER, FAINT, GREEN, INK, INK_SOFT, MUTED, RED, S1

FPS = 12
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
FILLED, HALF, TRACK = "━", "╸", "─"
SPARK = "▁▂▃▄▅▆▇█"
FLASH_S = 0.7
"""How long a node that just changed stays highlighted."""
MOVE_S = 2.0
"""How long a leaderboard move shows its arrow."""
EASE = 0.35
"""The share of the way a bar moves toward its score each frame."""
BAR = 14
PARTS_SHOWN = 4
PRUNED_SHOWN = 3
TOP = 8
FEED = 5
REPLAY_SPEED = 2.0
MAX_ROWS = 12
FOLD_S = 6.0
"""How long a finished walk stays open in System 1's stream before it folds to one line."""
LEGEND = f"┿ cut (best × {GAP:g})  ✓ kept  ✗ pruned  ⊘ budget  • read  ★ result"
NARROW = 110
"""Below this width the panel stacks the tree over the leaderboard instead of beside it."""
PHASE_NAMES: dict[Phase, str] = {
    "descend": "descend",
    "parts": "parts",
    "read": "read",
    "compare": "compare",
    "done": "ranked",
}
PHASE_HINTS: dict[Phase, str] = {
    "descend": "judging folders and groups of files, best first, then the files of the groups kept",
    "parts": "judging every part of the kept files by its card",
    "read": "reading the text of the best parts",
    "compare": "the top files side by side, asked in three orders",
    "done": "ranked",
}

Part = tuple[str, str]


# -- the state ----------------------------------------------------------------------------------------------------


@dataclass
class SearchState:
    """One tree walk, updated from traces as the search progresses."""

    call_id: str
    """The walk's own id (the trace's `search`)."""
    question: str
    scope: str | None = None
    search: str | None = None
    """The trace's id, once a trace is bound to the call."""
    phase: Phase | None = None
    """None until the first trace: the index may be refreshing."""
    nodes: dict[str, SearchNode] = field(default_factory=dict)
    children: dict[str | None, list[str]] = field(default_factory=dict)
    last: SearchTrace | None = None
    votes: list[Vote] = field(default_factory=list)
    ranking: list[Ranked] = field(default_factory=list)
    finished: bool = False
    status: str | None = None
    """How the call ended: `ok`, `error`, `refused`; None while it runs."""
    error: str = ""
    history: list[SearchTrace] = field(default_factory=list)
    phase_started: dict[Phase, int] = field(default_factory=dict)
    changed_at: dict[str, float] = field(default_factory=dict)
    shown: dict[str, float] = field(default_factory=dict)
    """Each bar as drawn, easing toward its score."""
    moving: set[str] = field(default_factory=set)
    feed: deque[str] = field(default_factory=lambda: deque(maxlen=FEED))
    order: list[str] = field(default_factory=list)
    """The leaderboard as last drawn, file ids best first."""
    moves: dict[str, tuple[int, float]] = field(default_factory=dict)

    def merge(self, trace: SearchTrace, now: float) -> None:
        self.search = trace.search
        if trace.phase not in self.phase_started:
            self.phase_started[trace.phase] = trace.elapsed_ms
        self.phase = trace.phase
        for node in trace.nodes:
            old = self.nodes.get(node.id)
            if old is None:
                self.children.setdefault(node.parent, []).append(node.id)
            self.nodes[node.id] = node
            self.changed_at[node.id] = now
            if node.score is not None and (old is None or old.score != node.score):
                self.moving.add(node.id)
                self.feed.appendleft(node.id)
            elif node.read is not None and (old is None or old.read is None):
                self.feed.appendleft(node.id)
        self.votes += trace.votes
        if trace.finished:
            self.ranking = trace.ranking
            self.finished = True
        self.last = trace
        self.history.append(trace)
        self._rank(now)

    def _rank(self, now: float) -> None:
        order = [n.id for n in self.files()[:TOP]]
        if order == self.order:
            return
        before = {nid: i for i, nid in enumerate(self.order)}
        for i, nid in enumerate(order):
            was = before.get(nid)
            if was is None:
                self.moves[nid] = (TOP, now)  # new in the top
            elif was != i:
                self.moves[nid] = (was - i, now)
        self.order = order

    def ended(self, status: str, content: str) -> None:
        self.status = status
        if status != "ok":
            self.error = content

    def ease(self) -> bool:
        """Move each bar a step toward its score; True while any still moves."""
        for nid in list(self.moving):
            node = self.nodes[nid]
            target = node.score or 0.0
            now = self.shown.get(nid, 0.0)
            if abs(target - now) < 0.004:
                self.shown[nid] = target
                self.moving.discard(nid)
            else:
                self.shown[nid] = now + (target - now) * EASE
        return bool(self.moving)

    def files(self) -> list[SearchNode]:
        judged = [n for n in self.nodes.values() if n.kind == "file" and n.score is not None]
        return sorted(judged, key=lambda n: -value(n))

    def count(self, *kinds: str) -> int:
        return sum(1 for n in self.nodes.values() if n.kind in kinds)

    @property
    def elapsed_ms(self) -> int:
        return self.last.elapsed_ms if self.last is not None else 0

    @property
    def live(self) -> bool:
        return not self.finished and self.status is None


def value(node: SearchNode) -> float:
    """A node's place among its siblings: its score in the ranking once there is one, else its card's."""
    return node.final if node.final is not None else (node.score or 0.0)


# -- drawing --------------------------------------------------------------------------------------------------


def runs(parts: list[Part]) -> list[Part]:
    """Neighbouring parts of one style as one."""
    out: list[Part] = []
    for text, style in parts:
        if out and out[-1][1] == style:
            out[-1] = (out[-1][0] + text, style)
        else:
            out.append((text, style))
    return out


def bar(p: float, width: int, fill: str, cut: float | None = None) -> list[Part]:
    """A line that fills to `p` in half cells over a light track, as the TUI's meters do; `cut`, the survivor
    rule's bar among the node's siblings, as a tick across it."""
    halves = round(min(max(p, 0.0), 1.0) * width * 2)
    full, half = divmod(halves, 2)
    tick = None if cut is None else min(width - 1, int(min(max(cut, 0.0), 1.0) * width))
    parts: list[Part] = []
    for i in range(width):
        if i == tick:
            parts.append(("┿" if i < full else "┼", f"bold {AMBER}"))
        elif i < full:
            parts.append((FILLED, fill))
        elif i == full and half:
            parts.append((HALF, fill))
        else:
            parts.append((TRACK, FAINT))
    return runs(parts)


def shimmer(width: int, frame: int) -> list[Part]:
    """An empty track with a dash running along it: the card is with System 1."""
    at = frame % (width + 3) - 2
    return runs([(FILLED, AMBER) if at <= i < at + 3 else (TRACK, FAINT) for i in range(width)])


def fit(text: str, width: int, *, keep_end: bool = False) -> str:
    """Fit a filename or symbol in terminal cells, including wide characters."""
    if width <= 0:
        return ""
    if cell_len(text) <= width:
        return text
    if not keep_end:
        return set_cell_size(text, width - 1) + "…"
    # The extension and basename carry more information than the leading path.
    suffix = text[len(text) - width + 1 :] if len(text) >= width else text
    while cell_len(suffix) >= width:
        suffix = suffix[1:]
    return "…" + suffix


def folder_of(state: SearchState, nid: str | None) -> str:
    """The folder the nearest tree node above `nid` stands for ('' at the top)."""
    while nid is not None:
        node = state.nodes.get(nid)
        if node is None:
            return ""
        if node.kind in ("root", "folder", "group"):
            head = node.label.partition(" · ")[0]
            return "" if head == "." else head
        nid = node.parent
    return ""


def short_label(state: SearchState, node: SearchNode) -> str:
    """A node's label without what its parents already say: `retry.py` under `providers`, a group by its
    members."""
    if node.kind in ("part", "root"):
        return node.label
    base = folder_of(state, node.parent)
    if node.kind == "file":
        return node.label[len(base) + 1 :] if base and node.label.startswith(base + "/") else node.label
    head, sep, rest = node.label.partition(" · ")
    rest = rest.strip("[]").replace("(files)", "files").replace("(files ", "files ").replace(")", "")
    if head in (base, "."):
        return rest or head
    if base and head.startswith(base + "/"):
        head = head[len(base) + 1 :]
    return head + ("/" if node.kind == "folder" else "") + (f" · {rest}" if sep else "")


def glyph(node: SearchNode, opened: bool) -> Part:
    match node.kind:
        case "root":
            return ("◉", INK)
        case "folder":
            return ("▾" if opened else "▸", INK)
        case "group":
            return ("◆" if opened else "◇", INK)
        case "file":
            return ("■" if opened else "□", GREEN if node.state == "chosen" else INK)
        case _:
            if node.state == "chosen":
                return ("★", GREEN)
            return ("•" if node.read is not None else "·", INK if node.read is not None else MUTED)


def mark(node: SearchNode, frame: int) -> Part:
    match node.state:
        case "asking" | "reading":
            return (SPINNER[frame % len(SPINNER)], AMBER)
        case "chosen":
            return ("★", f"bold {GREEN}")
        case "kept" | "opened" | "read":
            return ("✓", GREEN)
        case "pruned":
            return ("✗", MUTED)
        case "skipped":
            return ("⊘", AMBER)
        case _:
            return (" ", "")


def fill_of(node: SearchNode) -> str:
    match node.state:
        case "chosen":
            return GREEN
        case "kept" | "opened" | "read" | "reading":
            return INK
        case "pruned":
            return MUTED
        case "skipped":
            return AMBER
        case _:
            return INK_SOFT


def label_style(node: SearchNode) -> str:
    match node.state:
        case "chosen":
            return f"bold {GREEN}"
        case "pruned" | "skipped":
            return MUTED
        case "kept" | "opened" | "read":
            return f"bold {INK}" if node.kind in ("folder", "group", "file") else INK
        case _:
            return INK


def visible(state: SearchState, nid: str, show_pruned: bool) -> tuple[list[SearchNode], str | None]:
    """The children drawn under `nid`, best first, and a line for the rest: a file's best parts (and those read
    or chosen), a node's live children and its best pruned ones."""
    kids = sorted((state.nodes[k] for k in state.children.get(nid, [])), key=lambda n: (n.score is None, -value(n)))
    if kids and kids[0].kind == "part":
        shown = kids[:PARTS_SHOWN] + [n for n in kids[PARTS_SHOWN:] if n.state in ("reading", "read", "chosen")]
        rest = [n for n in kids[PARTS_SHOWN:] if n.state not in ("reading", "read", "chosen")]
        what = "parts"
    else:
        live = [n for n in kids if n.state != "pruned"]
        dead = [n for n in kids if n.state == "pruned"]
        shown_dead = dead[:PRUNED_SHOWN] if show_pruned else []
        shown = live + shown_dead
        rest = dead[len(shown_dead) :]
        what = "pruned"
    if not rest:
        return shown, None
    best = max((value(n) for n in rest), default=0.0)
    return shown, f"… {len(rest)} more {what}, best {best:.2f}"


Row = tuple[str, SearchNode | None, str]
"""A tree row: the guides before it, its node, or a summary line when there is no node."""


def tree_rows(state: SearchState, show_pruned: bool) -> list[Row]:
    rows: list[Row] = []

    def walk(nid: str, lead: str, last: bool, top: bool) -> None:
        rows.append((lead + ("" if top else "└─ " if last else "├─ "), state.nodes[nid], ""))
        kids, summary = visible(state, nid, show_pruned)
        under = lead + ("" if top else "   " if last else "│  ")
        total = len(kids) + (1 if summary else 0)
        for i, kid in enumerate(kids):
            walk(kid.id, under, i == total - 1, False)
        if summary:
            rows.append((under + "└─ ", None, summary))

    for root in state.children.get(None, []):
        walk(root, "", True, True)
    return rows


def node_line(state: SearchState, lead: str, node: SearchNode, width: int, now: float, frame: int) -> Content:
    # Leave room for the score and outcome before allocating space for a bar.
    # Deep paths and narrow panes can use smaller bars or just the numbers.
    lead = fit(lead, max(0, min(width // 4, width - 18)), keep_end=True)
    style = label_style(node)
    if now - state.changed_at.get(node.id, 0.0) < FLASH_S:
        style = f"bold {AMBER}"
    parts: list[Part] = [(lead, MUTED), glyph(node, bool(state.children.get(node.id))), (" ", "")]
    label = short_label(state, node)
    if node.kind == "root":
        return aligned(Content.assemble(*parts, (label, style)), Content.styled(node.detail, MUTED), width)

    suffix: list[Part] = []
    if node.kind == "part" and node.state == "reading":
        suffix = [(" reading", AMBER)]
    elif node.kind == "part" and node.read is not None:
        suffix = [(" read ", MUTED), (f"{node.read:.2f}", INK)]
    elif node.kind == "file" and node.final is not None and state.phase not in (None, "descend", "parts"):
        suffix = [(" → ", MUTED), (f"{node.final:.2f}", GREEN if node.state == "chosen" else INK)]
    # Align the bars even when only some rows have a second score.
    extra = 10 if state.phase in ("read", "compare", "done") else 0
    space = width - 10 - extra
    length = min(BAR, max(0, space - 22))
    label_w = max(1, space - len(lead) - length)
    label = fit(label, label_w, keep_end=node.kind != "part")
    parts += [(set_cell_size(label, label_w), style), (" ", "")]
    if node.score is None:
        parts += [*shimmer(length, frame), ("   … ", MUTED)]
    else:
        parent = state.nodes.get(node.parent) if node.parent else None
        cut = parent.cut if parent is not None and node.kind in ("folder", "group") else None
        if node.kind == "file" and state.last is not None:
            cut = state.last.file_cut
        shown = state.shown.get(node.id, node.score)
        score_style = f"bold {INK}" if node.score >= 0.5 else label_style(node)
        parts += [*bar(shown, length, fill_of(node), cut), (f" {node.score:.2f}", score_style)]
    return Content.assemble(*parts, (" ", ""), mark(node, frame), *suffix).truncate(width, ellipsis=True)


def tree(
    state: SearchState, width: int, now: float, frame: int, show_pruned: bool, max_rows: int | None = None
) -> tuple[Content, int]:
    """The tree as drawn, and how many of its rows `max_rows` left out (the last ones: best first, they are the
    least likely)."""
    if not state.nodes:
        if state.status not in (None, "ok"):
            return Content.assemble(("✗ the walk did not finish: ", RED), (state.error.strip()[:600], INK)), 0
        if state.status == "ok":
            return Content.assemble(("Nothing to search: the index is empty under this scope.", MUTED)), 0
        spin = SPINNER[frame % len(SPINNER)]
        return Content.assemble((f"{spin} ", AMBER), ("waiting for the index to be fresh…", MUTED)), 0
    rows = tree_rows(state, show_pruned)
    shown = rows if max_rows is None else rows[:max_rows]
    lines: list[Content] = []
    for lead, node, summary in shown:
        if node is None:
            lines.append(Content.assemble((lead, MUTED), (summary, f"italic {MUTED}")).truncate(width, ellipsis=True))
        else:
            lines.append(node_line(state, lead, node, width, now, frame))
    return Content("\n").join(lines), len(rows) - len(shown)


def arrow(state: SearchState, nid: str, now: float) -> Part:
    move = state.moves.get(nid)
    if move is None or now - move[1] > MOVE_S:
        return ("  ", "")
    delta = move[0]
    if delta >= TOP:
        return ("• ", AMBER)
    return ("▲ ", GREEN) if delta > 0 else ("▼ ", RED)


def leaderboard(state: SearchState, width: int, now: float, limit: int = TOP) -> Content:
    if state.finished and state.ranking:
        lines: list[Content] = []
        name_w = max(8, width - 4 - 8 - 6)
        names = short_paths([r.path for r in state.ranking[:limit]])
        for i, r in enumerate(state.ranking[:limit], 1):
            node = state.nodes.get(f"f:{r.path}")
            chosen = node is not None and node.state == "chosen"
            style = f"bold {GREEN}" if chosen else INK
            name = fit(names[r.path], name_w, keep_end=True)
            lines.append(
                Content.assemble(
                    (f"{i:>2} ", MUTED),
                    (set_cell_size(name, name_w), style),
                    (" ", ""),
                    *bar(r.score, 6, GREEN if chosen else INK),
                    (f" {r.score:.2f}", style),
                )
            )
            if r.where and chosen:  # where the result points, for the files it stands behind
                lines.append(Content.assemble(("    ↳ ", MUTED), (fit(r.where, width - 6), MUTED)))
        return Content("\n").join(lines)
    files = state.files()[:limit]
    if not files:
        return Content.assemble(("No files ranked yet", MUTED))
    name_w = max(8, width - 5 - 8 - 7)
    names = short_paths([n.label for n in files])
    lines = []
    for i, node in enumerate(files, 1):
        v = value(node)
        name = fit(names[node.label], name_w, keep_end=True)
        lines.append(
            Content.assemble(
                (f"{i:>2} ", MUTED),
                arrow(state, node.id, now),
                (set_cell_size(name, name_w), label_style(node)),
                (" ", ""),
                *bar(state.shown.get(node.id, v) if node.final is None else v, 6, fill_of(node)),
                (f" {v:.2f}", INK),
            )
        )
    return Content("\n").join(lines)


def compare(state: SearchState, width: int) -> Content:
    if not state.votes:
        if state.finished:
            return Content.assemble(("No comparison needed", MUTED))
        return Content.assemble(("Waiting for the top files", MUTED))
    paths = state.votes[0].order
    n = len(state.votes)
    names = short_paths(paths)
    name_w = max(1, width - n * 5 - 12)
    head = [("".ljust(name_w + 1), ""), *[(f"#{k + 1}".ljust(5), MUTED) for k in range(n)], ("mean", MUTED)]
    lines = [Content.assemble(*head)]
    for path in paths:
        probs = [v.probabilities.get(path, 0.0) for v in state.votes]
        mean = sum(probs) / len(probs)
        parts: list[Part] = [(set_cell_size(fit(names[path], name_w, keep_end=True), name_w), INK), (" ", "")]
        for p in probs:
            parts += [*bar(p, 4, INK), (" ", "")]
        parts += [*bar(mean, 6, GREEN if path == paths_best(state) else INK), (f" {mean:.2f}", f"bold {INK}")]
        lines.append(Content.assemble(*parts))
    return Content("\n").join(lines)


def paths_best(state: SearchState) -> str | None:
    """The file the votes favour, on average."""
    if not state.votes:
        return None
    paths = state.votes[0].order
    return max(paths, key=lambda p: sum(v.probabilities.get(p, 0.0) for v in state.votes), default=None)


def short_paths(paths: list[str]) -> dict[str, str]:
    """Paths without the folders they all share: `providers/retry.py` for `src/pkg/providers/retry.py`."""
    if len(paths) < 2:
        return {p: p for p in paths}
    split = [p.split("/")[:-1] for p in paths]
    common = 0
    while all(len(s) > common for s in split) and len({s[common] for s in split}) == 1:
        common += 1
    return {p: "/".join(p.split("/")[common:]) for p in paths}


def pips(done: int, total: int, width: int = 10) -> Part:
    lit = 0 if total <= 0 else min(width, round(done / total * width))
    return ("▰" * lit + "▱" * (width - lit), INK)


def histogram(state: SearchState) -> list[Part]:
    """The scores System 1 gave, in ten bins from 0 to 1."""
    bins = [0] * 10
    for node in state.nodes.values():
        if node.score is not None and node.kind != "root":
            bins[min(9, int(node.score * 10))] += 1
    top = max(bins) or 1
    return [
        (SPARK[0] if b == 0 else SPARK[max(1, round(b / top * (len(SPARK) - 1)))], INK_SOFT if b else FAINT)
        for b in bins
    ]


def stats(state: SearchState, width: int) -> Content:
    t = state.last
    if t is None:
        return Content.assemble(("Waiting for a decision", MUTED))
    secs = t.elapsed_ms / 1000
    return Content("\n").join(
        [
            Content.assemble(
                ("folders ", MUTED),
                (f"{t.opened}/{t.opened_budget}".ljust(8), INK),
                pips(t.opened, t.opened_budget),
            ),
            Content.assemble(
                ("files   ", MUTED),
                (f"{t.files}/{t.files_budget}".ljust(8), INK),
                pips(t.files, t.files_budget),
            ),
            aligned(Content.assemble((f"{secs:.1f}s", MUTED)), Content.assemble((f"≈${t.cost_usd:.4f}", INK)), width),
            Content.assemble(
                ("batches ", MUTED),
                (str(t.asks), f"bold {INK}"),
                (" · judged ", MUTED),
                (str(t.judged), INK),
            ),
            Content.assemble(("scores  0 ", MUTED), *histogram(state), (" 1", MUTED)),
        ]
    )


def header(state: SearchState, width: int, frame: int, replay: bool) -> Content:
    """Keep the current phase and elapsed time visible in a split terminal."""
    spin = SPINNER[frame % len(SPINNER)]
    secs = state.elapsed_ms / 1000
    status: list[Part]
    if state.error or state.status not in (None, "ok"):
        status = [(f"✗ {state.status}", f"bold {RED}")]
    elif state.finished:
        status = [("✓ ranked", f"bold {GREEN}"), (f" · {secs:.1f}s", MUTED)]
    elif state.phase is None:
        status = [(spin, AMBER), (" waiting for the index", MUTED)]
    else:
        status = [(spin, AMBER), (f" {secs:.1f}s", INK)]
    if replay:
        status = [(f"⟲ replay ×{REPLAY_SPEED:g}  ", f"bold {AMBER}"), *status]
    title = Content.assemble(("⌕ Tree walk", f"bold {S1}"), (f" · {state.scope}" if state.scope else "", MUTED))
    heading = aligned(title, Content.assemble(*status), width)
    if state.error:
        message = fit(" ".join(state.error.split()), width)
        return Content("\n").join([heading, Content.styled(message, RED)])
    if width < 92:
        steps = [
            (
                ("● " if phase in state.phase_started else "○ ") + PHASE_NAMES[phase],
                S1 if phase in state.phase_started else MUTED,
            )
            for phase in PHASES
        ]
        track = Content("  ").join(Content.styled(text, style) for text, style in steps)
        if track.cell_length > width:
            phase = PHASE_NAMES[state.phase] if state.phase else "index"
            track = Content.styled(f"{phase} · {state.last.asks if state.last else 0} batches", MUTED)
        return Content("\n").join([heading, track.truncate(width)])
    second: list[Part] = []
    current = PHASES.index(state.phase) if state.phase is not None else -1
    for i, phase in enumerate(PHASES):
        if i:
            second.append(("  ──  ", FAINT))
        started = state.phase_started.get(phase)
        if state.finished or i < current:
            if started is None:
                second.append(("– " + PHASE_NAMES[phase], MUTED))  # skipped: one file, no compare
                continue
            later = [state.phase_started[p] for p in PHASES[i + 1 :] if p in state.phase_started]
            took = ((later[0] if later else state.elapsed_ms) - started) / 1000
            second += [("● ", GREEN), (PHASE_NAMES[phase], INK)]
            if phase != "done":
                second.append((f" {took:.1f}s", MUTED))
        elif i == current:
            second += [(f"{spin} ", AMBER), (PHASE_NAMES[phase], f"bold {INK}")]
        else:
            second += [("○ ", MUTED), (PHASE_NAMES[phase], MUTED)]
    lines = [heading, Content.assemble(*second).truncate(width, ellipsis=True)]
    if state.phase is not None and state.live:
        lines.append(Content.assemble((PHASE_HINTS[state.phase], f"italic {MUTED}")).truncate(width, ellipsis=True))
    return Content("\n").join(lines)


def feed(state: SearchState, width: int, frame: int) -> Content:
    parts: list[Part] = [("latest  ", MUTED)]
    for i, nid in enumerate(state.feed):
        node = state.nodes[nid]
        if i:
            parts.append(("   ", ""))
        v = node.read if node.kind == "part" and node.read is not None else node.score
        what = "text " if node.kind == "part" and node.read is not None else ""
        parts += [
            (f"{what}{v or 0.0:.2f} ", f"bold {INK}"),
            mark(node, frame),
            (" ", ""),
            (fit(short_label(state, node), 26, keep_end=node.kind != "part"), INK),
        ]
    used = sum(len(p[0]) for p in parts)
    if used > width:
        return Content.assemble(*parts).truncate(width, ellipsis=True)
    return Content.assemble(*parts)


def card(state: SearchState, frame: int, width: int) -> Content:
    """Fold to the result, keeping its score visible next to a shortened path."""
    if state.status not in (None, "ok"):
        return Content.assemble(("✗ Tree walk · ", RED), (state.status, INK))
    if state.finished and state.ranking:
        best = state.ranking[0]
        head = Content.styled("★ ", GREEN)
        time_score = Content.assemble((f" {best.score:.2f}", GREEN), (f" · {state.elapsed_ms / 1000:.1f}s", MUTED))
        path = fit(best.path, width - head.cell_length - time_score.cell_length, keep_end=True)
        return head + Content.styled(path, INK) + time_score
    if state.finished or state.status == "ok":
        return Content.styled("Tree walk · no matches", MUTED)
    phase = PHASE_NAMES[state.phase] if state.phase else "index"
    return aligned(
        Content.styled(f"{SPINNER[frame % len(SPINNER)]} Tree walk · {phase}", S1),
        Content.styled(f"{len(state.order)} ranked" if state.order else "", MUTED),
        width,
    )


# -- the panel, the view ------------------------------------------------------------------------------------------


@dataclass
class Replay:
    source: SearchState
    state: SearchState
    started: float
    at: int = 0


class Control(Static):
    """A word in the panel's control row that does something when clicked."""

    DEFAULT_CSS = """
    Control {
        width: auto;
        height: 1;
        margin-right: 3;
        color: $muted;
    }
    Control:hover {
        color: $foreground;
        text-style: underline;
    }
    """

    def __init__(self, label: str, run: Callable[[], None], classes: str) -> None:
        super().__init__(label, classes=classes)
        self.run = run

    def on_click(self, event: events.Click) -> None:
        event.stop()  # the call's block would fold or unfold its output
        self.run()


class SearchPanel(Vertical):
    """A compact summary in a split terminal, with scores and replay available on demand."""

    DEFAULT_CSS = """
    SearchPanel {
        height: auto;
        background: $surface;
        border-left: wide $s1;
        padding: 0 1;
    }
    SearchPanel .decision-head, SearchPanel .decision-tree, SearchPanel .decision-section, SearchPanel .decision-feed {
        text-wrap: nowrap;
        text-overflow: ellipsis;
    }
    SearchPanel .decision-head {
        height: auto;
    }
    SearchPanel .decision-body {
        height: auto;
        layout: horizontal;
        margin-top: 1;
    }
    SearchPanel.-narrow .decision-body {
        layout: vertical;
    }
    SearchPanel .decision-tree {
        width: 3fr;
        height: auto;
    }
    SearchPanel .decision-side {
        width: 2fr;
        min-width: 0;
        height: auto;
        margin-left: 3;
    }
    SearchPanel.-narrow .decision-tree, SearchPanel.-narrow .decision-side {
        width: 1fr;
        margin-left: 0;
    }
    SearchPanel.-narrow .decision-side {
        margin-top: 1;
    }
    SearchPanel .decision-section {
        height: auto;
        margin-bottom: 1;
    }
    SearchPanel .decision-controls {
        height: 1;
    }
    SearchPanel .decision-feed {
        width: 1fr;
        height: 1;
    }
    SearchPanel.-folded .decision-body, SearchPanel.-folded .decision-feed {
        display: none;
    }
    """

    def __init__(self, state: SearchState) -> None:
        super().__init__(classes="decision-panel")
        self.state = state
        self.frame = 0
        self.folded = False
        self.all_rows = False
        self.replay: Replay | None = None
        self.dirty = True
        self._timer: Timer | None = None
        self._auto_fold: Timer | None = None

    def compose(self) -> ComposeResult:
        yield Static(classes="decision-head")
        with Horizontal(classes="decision-body"):
            yield Static(classes="decision-tree")
            with Vertical(classes="decision-side"):
                yield Static(classes="decision-section decision-board")
                yield Static(classes="decision-section decision-compare")
                yield Static(classes="decision-section decision-stats")
        with Horizontal(classes="decision-controls"):
            yield Control("▾ fold", self.toggle_fold, classes="decision-fold")
            yield Control("⟲ replay", self.start_replay, classes="decision-replay")
            yield Control("", self.toggle_rows, classes="decision-rows")
            yield Static(classes="decision-feed")

    def on_mount(self) -> None:
        self._timer = self.set_interval(1 / FPS, self.tick, pause=True)
        self.wake()

    def on_show(self) -> None:
        self.wake()

    def on_hide(self) -> None:
        if self._timer is not None:
            self._timer.pause()

    def on_resize(self) -> None:
        self.set_class(self.content_size.width < NARROW, "-narrow")
        self.wake()

    def on_click(self, event: events.Click) -> None:
        event.stop()  # a click in the panel is not one on the call's block

    @property
    def shown(self) -> SearchState:
        return self.replay.state if self.replay is not None else self.state

    def wake(self) -> None:
        """Something changed: draw on the next frame, and keep the frames coming while it moves."""
        self.dirty = True
        if self._timer is not None and self.is_on_screen:
            self._timer.resume()

    def tick(self) -> None:
        self.frame += 1
        now = time.monotonic()
        if (replay := self.replay) is not None:
            due = (now - replay.started) * 1000 * REPLAY_SPEED
            history = replay.source.history
            while replay.at < len(history) and history[replay.at].elapsed_ms <= due:
                replay.state.merge(history[replay.at], now)
                replay.at += 1
            if replay.at >= len(history) and not replay.state.moving:
                self.replay = None
            self.dirty = True
        state = self.shown
        moving = state.ease()
        lively = (
            state.live
            or moving
            or any(now - t < FLASH_S for t in state.changed_at.values())
            or any(now - t < MOVE_S for _, t in state.moves.values())
        )
        if self.dirty or lively:
            self.dirty = False
            self.draw(now)
        if not lively and not self.dirty and self.replay is None and self._timer is not None:
            self._timer.pause()  # settled: no frames until something changes

    def draw(self, now: float) -> None:
        state = self.shown
        head = self.query_one(".decision-head", Static)
        replay = self.query_one(".decision-replay", Control)
        rows = self.query_one(".decision-rows", Control)
        fold = self.query_one(".decision-fold", Control)
        fold.update("▸ unfold" if self.folded else "▾ fold")
        width = self.content_size.width or 48
        replay.display = self.state.finished and not self.folded and self.replay is None
        if self.folded:
            head.update(card(state, self.frame, width))
            rows.display = False
            return

        narrow = self.has_class("-narrow")
        compact = narrow and not self.all_rows
        side = self.query_one(".decision-board", Static).content_size.width or width
        tree_w = self.query_one(".decision-tree", Static).content_size.width or width
        head.update(header(state, width, self.frame, self.replay is not None))
        limit = (4 if self.screen.size.height <= 26 else 5) if compact else MAX_ROWS
        drawn, hidden = tree(state, tree_w, now, self.frame, True, None if self.all_rows else limit)
        if state.nodes and not compact:
            drawn = Content("\n").join([drawn, Content.assemble((LEGEND, f"italic {MUTED}"))])
        self.query_one(".decision-tree", Static).update(drawn)
        rows.display = self.all_rows or hidden > 0 or (narrow and state.last is not None)
        rows.update("▴ less" if self.all_rows else "▾ details" if narrow else f"▾ {hidden} more rows")
        board = "Result" if state.finished and state.ranking else "Top files"
        leaders = leaderboard(state, side, now, 3 if compact else TOP)
        self.query_one(".decision-board", Static).update(section(board, leaders))
        votes = self.query_one(".decision-compare", Static)
        counters = self.query_one(".decision-stats", Static)
        votes.display = counters.display = not compact
        if not compact:
            votes.update(section("Compare", compare(state, side)))
            counters.update(section("System 1", stats(state, side)))
        latest = self.query_one(".decision-feed", Static)
        latest.display = width >= 44
        if compact and state.last:
            summary = f"{state.last.asks} batches"
            if width >= 56:
                summary += f" · ≈${state.last.cost_usd:.4f}"
            latest.update(Content.styled(summary, MUTED))
        else:
            latest.update(feed(state, max(20, width - 40), self.frame))

    def now(self) -> None:
        """Draw at once, for a click: the next frame may be a while away."""
        self.cancel_fold()
        if self.is_on_screen:
            self.draw(time.monotonic())
        self.wake()

    def cancel_fold(self) -> None:
        if self._auto_fold is not None:
            self._auto_fold.stop()
            self._auto_fold = None

    def end(self, status: str, content: str) -> None:
        """The walk ended (`Search.find`): a finished one folds, after a moment to see its result."""
        self.state.ended(status, content)
        self.cancel_fold()
        if status == "ok" and not self.all_rows and not self.folded:
            self._auto_fold = self.set_timer(FOLD_S, self.toggle_fold)
        self.wake()

    def toggle_fold(self) -> None:
        self.folded = not self.folded
        if self.folded:
            self.replay = None
        self.set_class(self.folded, "-folded")
        self.now()

    def toggle_rows(self) -> None:
        self.all_rows = not self.all_rows
        self.now()

    def start_replay(self) -> None:
        source = self.state
        if not source.finished or not source.history:
            return
        fresh = SearchState(call_id=source.call_id, question=source.question, scope=source.scope)
        self.replay = Replay(source=source, state=fresh, started=time.monotonic())
        self.now()


def section(title: str, body: Content) -> Content:
    return Content("\n").join([Content.assemble((title, f"bold {MUTED}")), body])
