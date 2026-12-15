"""An activity log for the person following the task. Full context stays in the trace."""

from __future__ import annotations

import re

from textual.content import Content
from textual.widgets import Static

from callosum.terminal import count, plain, tool_detail
from callosum.tui.overview import aligned
from callosum.tui.theme import AMBER, GREEN, INK_SOFT, MUTED, RED, S_HEAD, S_S1, S_S2

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
PREVIEW_LINES = 6


def patch_lines(preview: str, width: int) -> list[Content]:
    """Render the bounded unified diff sent with a successful change. No filesystem reads on replay."""
    before = after = 0
    rows = []
    for row in plain(preview).expandtabs(4).splitlines():
        if hunk := HUNK.match(row):
            before, after = map(int, hunk.groups())
            if rows:
                rows.append(Content.styled("      ⋮", MUTED))
            continue
        if row[:1] not in ("+", "-", " "):
            continue
        sign, code = row[0], row[1:]
        number = before if sign == "-" else after
        before += sign != "+"
        after += sign != "-"
        style = {"+": f"{GREEN} on $added", "-": f"{RED} on $removed"}.get(sign, MUTED)
        detail = Content.styled(f" {sign} {code}", style)
        gutter = Content.styled(f"  {number:>4} ", MUTED)
        room = max(1, width - gutter.cell_length)
        line = detail.truncate(room, ellipsis=True)
        if sign != " ":
            line += Content.styled(" " * (room - line.cell_length), style)
        rows.append(gutter + line)
    return rows


def action(name: str, *, system1: bool) -> Content:
    tag = ("◆ S1  ", S_S1) if system1 else ("◇ S2  ", S_S2)
    return Content.assemble(tag, (name.ljust(8), S_HEAD))


class Reading(Static):
    """Combine consecutive file reads and deduplicate paths while the context grows."""

    def __init__(self) -> None:
        super().__init__(classes="reading")
        self.paths: dict[str, None] = {}
        self.expanded = False

    def add(self, paths: list[str]) -> None:
        self.paths.update(dict.fromkeys(paths))
        self.redraw()

    def on_resize(self) -> None:
        self.redraw()

    def on_click(self) -> None:
        self.expanded = not self.expanded
        self.redraw()

    def redraw(self) -> None:
        head = action("Open", system1=True)
        width = self.content_size.width or 80
        paths = list(self.paths)
        if self.expanded:
            self.update(head + Content.styled(("\n" + " " * head.cell_length).join(paths), INK_SOFT))
            return
        showing = min(3, len(paths))
        while showing > 1 and (head + Content(", ".join(paths[:showing]))).cell_length > width - 9:
            showing -= 1
        extra = len(paths) - showing
        body = head + Content.styled(", ".join(paths[:showing]), INK_SOFT)
        suffix = Content.styled(f"+{extra} more" if extra else "", MUTED)
        self.update(aligned(body, suffix, width))


def search_line(event: dict) -> Static:
    result = event.get("error") or count(len(event.get("shown", [])), "result")
    summary = "Keywords" if event.get("tier") == "keywords" else "Project tree"
    return Static(action("Search", system1=True) + Content.styled(f"{summary} · {result}", INK_SOFT), classes="reading")


class Operation(Static):
    """A single command or change in the conversation, updated in place as it completes."""

    def __init__(self, event: dict) -> None:
        super().__init__(classes="operation")
        self.system1 = bool(event.get("own"))
        self.kind = event.get("owner") or ("run" if event["name"] == "bash" else event["name"])
        self.subject = " ".join(plain(event["summary"]).split())[:200]
        self.result: dict | None = None
        self.detached = self.expanded = False
        self.redraw()

    def on_resize(self) -> None:
        self.redraw()

    def on_click(self) -> None:
        self.expanded = not self.expanded
        self.redraw()

    def finish(self, result: dict) -> None:
        self.result = result
        self.redraw()

    def redraw(self) -> None:
        width = self.content_size.width or 80
        result = self.result
        change = result.get("change") if result else None
        name = "Create" if change and change.get("created") else self.kind.capitalize()
        head = action(name, system1=self.system1)
        head += Content.styled(change["path"] if change else self.subject, INK_SOFT)
        tail: list[Content] = []
        if not result:
            status = Content.styled("↷ Background" if self.detached else "… Running", AMBER)
        elif change:
            if change.get("added") is not None and change.get("removed") is not None:
                status = Content.assemble((f"+{change['added']}", GREEN), (f"  −{change['removed']}", RED))
            else:
                status = Content.styled("✓ Saved", GREEN)
            rows = patch_lines(change.get("preview", ""), width)
            if len(rows) > PREVIEW_LINES and not self.expanded:
                tail.extend(rows[:PREVIEW_LINES])
                tail.append(Content.styled("       … Click to expand", MUTED))
            else:
                tail.extend(rows)
        else:
            mark, style = {
                "killed": ("■ Stopped", AMBER),
                "refused": ("⊘ Held", AMBER),
            }.get(
                result.get("status"),
                ("✓ Passed" if self.kind == "check" else "✓ Done", GREEN) if result["ok"] else ("✗ Failed", RED),
            )
            status = Content.styled(mark, style)
            if detail := tool_detail(result, check=self.kind == "check"):
                line = Content.styled("      " + detail, RED if not result["ok"] else MUTED)
                tail.append(line if self.expanded else line.truncate(width, ellipsis=True))
        top = head + Content("  ") + status if self.expanded else aligned(head, status, width)
        self.update(Content("\n").join([top, *tail]))


class ReceiptView(Static):
    """Collapse a successful check list. Failures, caveats and additional notes always remain visible."""

    def __init__(self, text: str) -> None:
        super().__init__(classes="receipt")
        self.full = plain(text)
        self.expanded = False
        self.redraw()

    def on_click(self) -> None:
        self.expanded = not self.expanded
        self.redraw()

    def redraw(self) -> None:
        body = self.full
        first, marker, rest = body.partition("\n\nChecks after the last change\n")
        checks, _, extra = rest.partition("\n\n")
        lines = checks.splitlines()
        compact = marker and lines and all(line.startswith("- ✓ ") for line in lines)
        status = Content("")
        if compact:
            if self.expanded:
                status = Content.styled("  ▴", MUTED)
            else:
                body = first + ("\n" + extra if extra else "")
                status = Content.styled(f"  ✓ {count(len(lines), 'check')} passed  ▾", GREEN)
        result = Content.assemble(("◆ System 1", S_S1), (" · Result", MUTED)) + status
        for line in body.splitlines():
            if line.strip():
                parts = [(part, S_HEAD if i % 2 else INK_SOFT) for i, part in enumerate(line.split("`"))]
                result += Content.assemble("\n  ", *parts)
        self.update(result)
