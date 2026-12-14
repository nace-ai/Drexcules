"""Ending the work.

In a classic loop the work ends when the model replies without a tool call, and its last round is a summary of what
it did. Here the end is System 1's decision, and where the changed files and the checks run since say it all, System
1 writes the final message itself from those facts (the receipt), with no System 2 round. This module holds the
facts (what this request changed), the receipt, and what can hold an ending back: the finish gate (`gate.py`: a
changed file that no longer parses), System 1's reading of the change (`review`, an experiment), its word on an
answer that says the work is not done, and on a step System 2 wrote after the work looked done.
"""

from __future__ import annotations

import asyncio
import contextlib
import difflib
import hashlib
import re
import stat
import subprocess
from typing import TYPE_CHECKING

from callosum import prompts
from callosum.abilities import Ability
from callosum.abilities.checks import check_command
from callosum.abilities.finish import gate
from callosum.decisions import MORE_WORK, REVIEW, UNFINISHED, Decision
from callosum.environment import process_env
from callosum.llm.messages import AssistantMessage
from callosum.secret_files import secret
from callosum.system1.protocol import NoulAnswer, NoulQuestion
from callosum.tools import summary
from callosum.verification import FAILED_SUMMARY
from callosum.workspace.index import walk

if TYPE_CHECKING:
    from callosum.runtime import Runtime

# Files a run leaves behind that no one means as a change: caches and build output, when no .gitignore hides them.
SEEN = "\t"  # in a git snapshot, between what git says of a file and its content (`changes`)
JUNK = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.DS_Store)(/|$)|\.py[co]$")


def moved(before: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """Two snapshots (size:mtime by path) as changes: A, M, D, and "moved from <path>" for a file that left one path
    and arrived at another unchanged (a move keeps size and mtime)."""
    out = {p: "M" for p in now if p in before and now[p] != before[p]}
    gone: dict[str, list[str]] = {}
    for p in before:
        if p not in now:
            gone.setdefault(before[p], []).append(p)
    for p in now:
        if p not in before:
            twins = gone.get(now[p])
            out[p] = f"moved from {twins.pop(0)}" if twins else "A"
    out.update({p: "D" for paths in gone.values() for p in paths})
    return out


def _text(root, name: str) -> str | None:
    """Only ordinary, small project text is allowed in a review, including its before image."""
    path = root / name
    if secret(name) or path.is_symlink():
        return None
    try:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > 1_000_000
            or not path.resolve().is_relative_to(root.resolve())
        ):
            return None
        body = path.read_text(encoding="utf-8")
        return None if "\x00" in body else body
    except (OSError, ValueError, RuntimeError):
        return None


class Finish(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.before: tuple[str, dict[str, str]] = ("none", {})  # the folder as the request found it (`changes`)
        self.kept: dict[str, str] = {}  # the files already changed when the request came, as they were then (`found`)
        self.seen: dict[str, str] = {}  # what this request had changed at the latest move that looked
        self.after = 0  # the last job that had finished when that changed: checks count from after it
        self.reviewed: tuple[str, float | None] = ("", None)  # the change System 1 last read, and what it gave it
        self.sent_back = False  # this request's change has gone back to System 2 on System 1's doubt once
        self.gated = False  # this request's end has gone back to System 2 on the finish gate once
        self.hashes: dict[tuple[str, int, int], str] = {}  # a changed file's content by its path, size and mtime

    def new_request(self) -> None:
        self.sent_back = self.gated = False
        self.reviewed = ("", None)
        self.seen, self.after = {}, 0

    # ------------------------------------------------------------------ what this request changed
    def changes(self) -> tuple[str, dict[str, str]]:
        """What the folder holds now, to compare with later: ("git", `git status` and `git diff --numstat` lines by
        path) in a git work tree; off git ("files", size and mtime by path), or ("none", {}) past snapshot_files."""

        def git(*argv: str) -> str:
            result = subprocess.run(
                ["git", *argv], env=process_env(), cwd=self.cwd, capture_output=True, check=True, timeout=5
            )
            return result.stdout.decode("utf-8", errors="replace")

        try:
            status = git("status", "--porcelain", "-z", "--no-renames", "-uall", "--", ".")
            if not status:
                return "git", {}
            # Porcelain paths are always rooted at the top of the tree. Restrict both snapshots to cwd.
            prefix = "" if (self.cwd / ".git").exists() else git("rev-parse", "--show-prefix").rstrip("\n")
            out = {
                item[3:].removeprefix(prefix): item[:2].strip()
                for item in status.split("\0")
                if item and item[3:].startswith(prefix) and not JUNK.search(item[3:])
            }
        except (OSError, subprocess.SubprocessError):
            return self._snapshot()
        if any(flag != "??" for flag in out.values()):
            # A repository without a first commit has status but no HEAD yet.
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                counts = git(
                    "diff",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--no-renames",
                    "--relative",
                    "--numstat",
                    "-z",
                    "HEAD",
                    "--",
                    ".",
                )
                for row in counts.split("\0"):
                    parts = row.split("\t", 2)
                    if len(parts) == 3 and parts[2] in out:
                        out[parts[2]] += f" +{parts[0]} -{parts[1]}"
        return "git", {p: f"{v}{SEEN}{self.content(p)}" for p, v in out.items()}

    def content(self, path: str) -> str:
        """A file's content as a short hash, read again only when its size or mtime moves; past 8 MB, those alone."""
        try:
            st = (self.cwd / path).lstat()
            if st.st_size > 8_000_000 or not stat.S_ISREG(st.st_mode) or secret(path):
                return f"{st.st_size}:{st.st_mtime_ns}"
            key = (path, st.st_size, st.st_mtime_ns)
            if key not in self.hashes:
                self.hashes[key] = hashlib.sha1((self.cwd / path).read_bytes()).hexdigest()[:12]
            return self.hashes[key]
        except OSError:
            return ""

    def fingerprint(self) -> str:
        """The change so far, as a hash: git's diff, or off git the changed files' sizes and times."""
        try:
            run = subprocess.run(
                ["git", "diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", "."],
                env=process_env(),
                cwd=self.cwd,
                capture_output=True,
                timeout=10,
            )
            if run.returncode == 0:
                return hashlib.sha1(run.stdout).hexdigest()[:12]
        except (OSError, subprocess.TimeoutExpired):
            pass
        kind, now = self.changes()
        before = self.before[1] if kind == self.before[0] else {}
        return hashlib.sha1(
            repr(sorted(moved(before, now).items() if kind == "files" else now.items())).encode()
        ).hexdigest()[:12]

    def _snapshot(self) -> tuple[str, dict[str, str]]:
        if not self.settings.workspace:
            return "none", {}
        out: dict[str, str] = {}
        for n, (rel, st) in enumerate(walk(self.cwd)):
            if n >= self.settings.snapshot_files:
                return "none", {}
            if not JUNK.search(rel):
                out[rel] = f"{st.st_size}:{st.st_mtime_ns}"
        return "files", out

    def found(self) -> tuple[str, dict[str, str]]:
        """The folder as the request finds it (`changes`), keeping the text of the files already changed by then: what
        this request changes in them is counted from there, not from the last commit (`counted`)."""
        before = self.changes()
        self.kept = {
            path: body
            for path in (list(before[1])[:50] if before[0] == "git" else [])
            if (body := _text(self.cwd, path)) is not None
        }
        return before

    def counted(self, changed: dict[str, str]) -> dict[str, str]:
        """`changed` as the receipt says it: a file git does not track "new", not "??", where the request made it, and
        the lines of a file already changed (or untracked) when the request came counted from then. git counts from the last commit: the second request on a
        file read "M +47 -0" for the 21 lines it added (22 Nov 2026)."""
        out = {path: "new" if how == "??" else how for path, how in changed.items()}
        for path, how in changed.items():
            if path in self.kept and (body := _text(self.cwd, path)) is not None:
                was, now = self.kept[path].splitlines(), body.splitlines()
                ops = difflib.SequenceMatcher(None, was, now).get_opcodes()
                added = sum(j2 - j1 for tag, _, _, j1, j2 in ops if tag in ("replace", "insert"))
                removed = sum(i2 - i1 for tag, i1, i2, _, _ in ops if tag in ("replace", "delete"))
                out[path] = f"{'M' if how == '??' else how.split()[0]} +{added} -{removed}"
        return out

    def git_delta(self, now: dict[str, str]) -> dict[str, str]:
        before = self.before[1] if self.before[0] == "git" else {}
        changed = {p: v.split(SEEN)[0] for p, v in now.items() if before.get(p) != v}
        # Restoring a previously dirty file to HEAD (or removing an untracked one) is a change too.
        for path in before.keys() - now.keys():
            changed[path] = "M" if (self.cwd / path).exists() else "D"
        return changed

    async def changed(self) -> dict[str, str]:
        """What this request changed: by git; off git, by the folder's files before and after (a command's changes
        too, and moves); else the files the agent wrote or edited."""
        kind, now = await asyncio.to_thread(self.changes)  # git status takes ~0.3 s on a large tree: not on the loop
        before_kind, before = self.before
        if kind == "git":
            return self.git_delta(now)
        if kind == "files" and before_kind == "files":
            return moved(before, now)
        mine = [j for j in self.rt.jobs.values() if j.started >= self.rt.request_at and j.result is not None]
        return {str(j.call.arguments["path"]): "edited" for j in mine if j.change is not None}

    def marks(self, changed: dict[str, str]) -> dict[str, str]:
        """The changed files with their size and mtime: a file changed again still reads "M" (or "A") off git."""
        out = {}
        for path, how in changed.items():
            try:
                st = (self.cwd / path).stat()
            except OSError:
                out[path] = how
            else:
                out[path] = f"{how} {st.st_size}:{st.st_mtime_ns}"
        return out

    def diff(self) -> str:
        """Only the current request's changes. Exclude unrelated dirty files and sensitive paths."""
        kind, now = self.changes()
        if kind != "git":
            return ""
        parts, clean = [], []
        for path, flag in sorted(self.git_delta(now).items())[:40]:
            if secret(path) or (self.cwd / path).is_symlink():
                continue
            body = "" if flag.startswith("D") else _text(self.cwd, path)
            if body is None:
                continue
            if path in self.kept:
                delta = difflib.unified_diff(self.kept[path].splitlines(), body.splitlines(), path, path, lineterm="")
                parts.append("\n".join(delta)[:4000])
            elif path in self.before[1]:
                continue  # pre-existing changes without a safe before image
            elif flag == "??":
                parts.append(f"new file {path}:\n{body[:2000]}")
            else:
                clean.append(path)
        if clean:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                run = subprocess.run(
                    [
                        "git",
                        "--literal-pathspecs",
                        "diff",
                        "--no-ext-diff",
                        "--no-textconv",
                        "--relative",
                        "--no-renames",
                        "HEAD",
                        "--",
                        *clean,
                    ],
                    env=process_env(),
                    cwd=self.cwd,
                    capture_output=True,
                    timeout=10,
                    check=True,
                )
                parts.insert(0, run.stdout[:16000].decode(errors="replace"))
        return "\n".join(s for s in parts if s.strip())[:16000]

    def changed_by(self) -> int:
        """The latest finished job that can have made a change just seen: the checks that count come after it. Among
        the jobs since the last change seen, the last that writes (a test run after an edit in one step is a check of
        it); when none plainly does, the last of them all."""
        since = [j for j in self.rt.jobs.values() if j.result is not None and j.number > self.after]
        writers = [j.number for j in since if j.changed]
        return max(writers or [j.number for j in since], default=self.after)

    def saw(self, changed: dict[str, str]) -> None:
        """A move has looked at what the request changed. When that differs from the last look (a command changed
        files: a script, `sed -i`), the checks that ran before do not show it works: the ones that count come after."""
        marks = self.marks(changed)
        if marks != self.seen:
            self.seen, self.after = marks, self.changed_by()

    # ------------------------------------------------------------------ the ending
    async def review(self, moment: str) -> float | None:
        """System 1's reading of the change against the request: P(it resolves it). Asked once per state of the change."""
        diff = await asyncio.to_thread(self.diff)
        mark = hashlib.sha1(diff.encode()).hexdigest()
        if not diff or mark == self.reviewed[0]:
            return self.reviewed[1] if diff else None
        request = "\n\n".join(e.text for e in self.timeline.entries if e.kind == "user")
        state = f"THE REQUEST\n{request[:9000]}\n\nTHE CHANGE THE AGENT MADE (git diff)\n{diff[:9000]}"
        asked = await self.s1.ask(state, {"resolves": NoulQuestion(instructions=REVIEW)})
        answer = asked.answers.get("resolves")
        p = answer.noul if isinstance(answer, NoulAnswer) else None
        self.reviewed = (mark, p)
        if p is not None:
            self.timeline.add("note", f"System 1 read the change against the request: {p:.2f} that it resolves it")
            self.emit(
                Decision(
                    "review",
                    moment,
                    "read",
                    probabilities={"resolves": p, "not": 1 - p},
                    latency_ms=round(asked.latency_ms),
                ).event()
            )
        return p

    async def held(self) -> bool:
        """The finish gate (`gate.py`): the work is to end and a file this request changed no longer parses. System 2
        goes back to it, told what does not parse and what the request was (Mingbird re-reads the task at its gate).
        Once a request: a second end stands, so a file the user wants that way cannot hold the work forever."""
        if self.gated or not self.settings.finish_gate or not self.rt.wrote:
            return False
        broken = await asyncio.to_thread(gate.broken, self.cwd, list(await self.changed()), self.kept)
        if not broken:
            return False
        self.gated, self.rt.text_only, self.rt.text_only_streak = True, None, 0
        request = "\n\n".join(e.text for e in self.timeline.entries if e.kind == "user")
        listed = "\n".join(f"- {b}" for b in broken[:8])
        self.inbox.append(prompts.GATE.format(broken=listed, request=request[-3000:]))
        self.timeline.add("note", f"The work was to end, but files it changed no longer parse:\n{listed}")
        self.emit(Decision("gate", f"step {self.rt.steps}: the end", "edit", extra={"broken": broken[:8]}).event())
        self.rt.launch("edit")
        return True

    def doubted(self, p: float | None) -> bool:
        """A change System 1 doubts goes back to System 2, once a request."""
        if p is None or p >= self.settings.review_lo or self.sent_back:
            return False
        self.sent_back = True
        self.inbox.append(prompts.DOUBTED.format(p=p))
        return True

    async def receipt(self) -> str:
        """System 1's end of the work, from facts only: what changed in this request and the checks run since."""
        changed = await asyncio.to_thread(self.counted, await self.changed())  # a diff of each file: not on the loop
        mine = [j for j in self.rt.jobs.values() if j.started >= self.rt.request_at and j.result is not None]
        if not changed:
            return ""
        last_edit = max([j.number for j in mine if j.change is not None] + [self.after])
        checks = [
            (j, command)
            for j in sorted(mine, key=lambda j: j.number)
            if j.number >= last_edit and (command := check_command(j))
        ]
        lines = ["Done. Changed: " + ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:12]) + "."]
        if checks:
            lines.append("\nChecks after the last change:")
            for j, command in checks[-3:]:
                assert j.result is not None
                output = [line.strip() for line in j.result.content.splitlines() if line.strip()]
                failure = next((line for line in reversed(output) if FAILED_SUMMARY.search(line)), "")
                tail = failure or (output[-1] if output else "")
                mark = "✓" if j.result.status == "ok" and not failure else "✗"
                lines.append(f"- {mark} `{command[:120]}` → {tail[:160]}")
        elif any(j.number > last_edit and j.call.name in ("bash", "py") for j in mine):
            lines.append("\nNo check has completed since the last change.")
        else:
            lines.append("\nNo command has run since the last change.")
        if self.reviewed[1] is not None:
            lines.append(f"\nSystem 1 read the change against the request: {self.reviewed[1]:.2f} that it resolves it.")
        if text := self.rt.status.latest_text():
            lines.append(f"\nThe agent's last note: {text[:400]}")
        lines.append(
            "\n(System 1 wrote this receipt from the changes and the checks; ask for details if you want them.)"
        )
        return "\n".join(lines)

    async def end(self, decision: Decision) -> None:
        """System 1 ends the work: with its receipt when it chose one and there is one, else System 2's answer."""
        if await self.held():
            return
        finish = decision.extra.get("finish")
        by_receipt = isinstance(finish, dict) and finish.get("receipt", 0) >= self.settings.threshold
        if by_receipt and (receipt := await self.receipt()):
            self.by_receipt(receipt)
            return
        self.rt.launch("done")

    def by_receipt(self, receipt: str) -> None:
        """The changes and the checks speak for themselves: the work ends on them, with no System 2 round to say so."""
        self.counts["receipt"] = self.counts.get("receipt", 0) + 1
        self.timeline.add("say", receipt, "System 1's receipt")
        self.inbox.append(prompts.RECEIPT_NOTE.format(receipt=receipt))
        self.emit({"type": "agent", "kind": "done", "text": receipt, "receipt": True})
        self.rt.finish_work()

    async def more_work(self, msg: AssistantMessage) -> bool:
        """System 1's word on the step System 2 wrote after the work looked done: does it find out something new?"""
        calls = "\n".join(f"- {c.name}: {summary(c)[:400]}" for c in msg.tool_calls)
        said = f" wrote: {msg.text.strip()[:600]}\nand" if msg.text.strip() else ""
        now = f"The work looked done to System 1. The agent's next step{said} would run:\n{calls}"
        asked = await self.s1.ask(self.timeline.render(now), {"more": NoulQuestion(instructions=MORE_WORK)})
        answer = asked.answers.get("more")
        p = answer.noul if isinstance(answer, NoulAnswer) else 1.0  # System 1 down: System 2's own step stands
        action = "more" if p >= self.settings.threshold else "done"
        self.emit(
            Decision(
                "next",
                f"step {self.rt.steps}: the agent's next step",
                action,
                probabilities={"more": p, "re-check": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return action == "more"

    async def unfinished(self) -> bool:
        """System 1's word on the answer that was to end the work: does it say the work is not done yet?"""
        now = "The agent has just written the answer that ends the work."
        asked = await self.s1.ask(self.timeline.render(now), {"unfinished": NoulQuestion(instructions=UNFINISHED)})
        answer = asked.answers.get("unfinished")
        p = answer.noul if isinstance(answer, NoulAnswer) else 0.0
        action = "reopen" if p >= self.settings.threshold else "done"
        self.emit(
            Decision(
                "unfinished",
                f"step {self.rt.steps}: the answer",
                action,
                probabilities={"unfinished": p, "done": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return action == "reopen"
