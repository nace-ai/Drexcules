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
import os
import re
import stat
import subprocess
from typing import TYPE_CHECKING

from drexcules import changes, prompts, worktree
from drexcules.abilities import Ability
from drexcules.abilities.checks import check_command
from drexcules.abilities.finish import gate
from drexcules.decisions import MORE_WORK, REVIEW, UNFINISHED, Decision
from drexcules.environment import git_executable, process_env
from drexcules.llm.messages import AssistantMessage
from drexcules.secret_files import secret
from drexcules.system1.protocol import NoulAnswer, NoulQuestion
from drexcules.tools import summary
from drexcules.verification import outcome
from drexcules.workspace.index import walk

if TYPE_CHECKING:
    from drexcules.runtime import Runtime
    from drexcules.tools import Job

# Files a run leaves behind that no one means as a change: caches and build output, when no .gitignore hides them.
SEEN = "\t"  # in a git snapshot, between what git says of a file and its content (`changes`)
JUNK = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.DS_Store)(/|$)|\.py[co]$")


def version(st: os.stat_result) -> str:
    """A replacement can preserve size and mtime. A rename can change ctime alone."""
    return f"{st.st_dev}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}/{st.st_ctime_ns}"


def moved(before: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """Compare full versions in place and identify renames by file identity, size and mtime."""
    out = {p: "M" for p in now if p in before and now[p] != before[p]}
    gone: dict[str, list[str]] = {}
    for p in before:
        if p not in now:
            gone.setdefault(before[p].partition("/")[0], []).append(p)
    for p in now:
        if p not in before:
            twins = gone.get(now[p].partition("/")[0])
            out[p] = f"moved from {twins.pop(0)}" if twins else "A"
    out.update({p: "D" for paths in gone.values() for p in paths})
    return out


class Finish(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.before: tuple[str, dict[str, str]] = ("none", {})  # the folder as the request found it (`changes`)
        self.kept: dict[str, str] = {}  # the files already changed when the request came, as they were then (`found`)
        self.seen: dict[str, str] = {}  # what this request had changed at the latest move that looked
        self.after = 0  # first job eligible for verification, possibly the command that wrote and tested
        self.observed = 0  # last completed job at the previous observation
        self.reviewed: tuple[str, float | None] = ("", None)  # the change System 1 last read, and what it gave it
        self.sent_back = False  # this request's change has gone back to System 2 on System 1's doubt once
        self.gated = False  # this request's end has gone back to System 2 on the finish gate once
        self.hashes: dict[str, tuple[str, str]] = {}  # path -> (latest version, content digest)

    def new_request(self) -> None:
        self.sent_back = self.gated = False
        self.reviewed = ("", None)
        self.seen, self.after, self.observed = {}, 0, 0

    # ------------------------------------------------------------------ what this request changed
    def changes(self) -> tuple[str, dict[str, str]]:
        """What the folder holds now, to compare with later: ("git", `git status` and `git diff --numstat` lines by
        path) in a git work tree; off git ("files", local version by path), or ("none", {}) past snapshot_files."""

        def git(*argv: str) -> str:
            result = subprocess.run(
                [git_executable(), *argv], env=process_env(), cwd=self.cwd, capture_output=True, check=True, timeout=5
            )
            return result.stdout.decode("utf-8", errors="replace")

        try:
            out = {p: code.strip() for p, code in worktree.status(self.cwd).items() if not JUNK.search(p)}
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
        """Hash each changed Git file once per version, except large or sensitive files."""
        try:
            st = (self.cwd / path).lstat()
            stamp = version(st)
            if st.st_size > 8_000_000 or not stat.S_ISREG(st.st_mode) or secret(path):
                return stamp
            if (entry := self.hashes.get(path)) and entry[0] == stamp:
                return entry[1]
            digest = hashlib.sha1((self.cwd / path).read_bytes()).hexdigest()[:12]
            self.hashes[path] = (stamp, digest)
            return digest
        except OSError:
            return ""

    def fingerprint(self) -> str:
        """The change so far, as a hash: git's diff, or off git the changed files' sizes and times."""
        try:
            run = subprocess.run(
                [git_executable(), "diff", "--no-ext-diff", "--no-textconv", "HEAD", "--", "."],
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
        for n, (rel, st) in enumerate(walk(self.cwd, dotfiles=True)):
            if n >= self.settings.snapshot_files:
                return "none", {}
            if not JUNK.search(rel):
                out[rel] = version(st)
        return "files", out

    def found(self) -> tuple[str, dict[str, str]]:
        """The folder as the request finds it (`changes`), keeping the text of the files already changed by then: what
        this request changes in them is counted from there, not from the last commit (`counted`)."""
        before = self.changes()
        self.kept = {
            path: body
            for path in (list(before[1])[:50] if before[0] == "git" else [])
            if (body := worktree.safe_text(self.cwd, path)) is not None
        }
        return before

    def counted(self, changed: dict[str, str]) -> dict[str, str]:
        """`changed` as the receipt says it: a file git does not track "new", not "??", where the request made it, and
        the lines of a file already changed (or untracked) when the request came counted from then. git counts from the last commit: the second request on a
        file read "M +47 -0" for the 21 lines it added (22 Nov 2026)."""
        out = {path: "new" if how == "??" else how for path, how in changed.items()}
        for path, how in changed.items():
            if path in self.kept and (body := worktree.safe_text(self.cwd, path)) is not None:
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

    async def changed(self, *, observe: bool = False) -> dict[str, str]:
        """What this request changed: by git; off git, by the folder's files before and after (a command's changes
        too, and moves); else the files the agent wrote or edited."""
        if self.settings.inspect:
            return {}
        kind, now = await asyncio.to_thread(self.changes)  # git status takes ~0.3 s on a large tree: not on the loop
        before_kind, before = self.before
        if kind == "git":
            changed = self.git_delta(now)
        elif kind == "files" and before_kind == "files":
            changed = moved(before, now)
        else:
            mine = [j for j in self.rt.jobs.values() if j.started >= self.rt.request_at and j.result is not None]
            changed = {str(j.call.arguments["path"]): "edited" for j in mine if j.change is not None}
            if observe and changed:
                now = await asyncio.to_thread(lambda: {p: self.content(p) for p in changed})
        if observe:
            # Reuse the same snapshot. Statting every file again on the event loop can also race a save.
            self.saw({p: now.get(p, how) for p, how in changed.items()})
        return changed

    async def for_move(self) -> dict[str, str]:
        """Don't attribute unrelated edits to a question answered entirely through reads.

        Any command might write, including an older background job still running
        during this request. Unknown tool types also get a full check.
        """
        if self.rt.wrote or any(
            j.call.name not in {"look", "read", "search", "web_search"}
            and (j.ended is None or j.ended >= self.rt.request_at)
            for j in self.rt.jobs.values()
        ):
            return await self.changed(observe=True)
        return {}

    def diff(self) -> str:
        """Only the current request's changes. Exclude unrelated dirty files and sensitive paths."""
        kind, now = self.changes()
        if kind != "git":
            return ""
        parts, clean = [], []
        for path, flag in sorted(self.git_delta(now).items())[:40]:
            if secret(path) or (self.cwd / path).is_symlink():
                continue
            body = "" if flag.startswith("D") else worktree.safe_text(self.cwd, path)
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
                        git_executable(),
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

    def saw(self, versions: dict[str, str]) -> None:
        """Only checks since the latest change can support a receipt.

        A command can write and verify in one step. If a new version arrives while
        deciding, with no intervening job, all previous checks predate that save.
        """
        since = [j for j in self.rt.jobs.values() if j.result is not None and j.number > self.observed]
        latest = max((j.number for j in since), default=self.observed)
        if versions != self.seen:
            self.seen = versions
            self.after = max((j.number for j in since if j.changed), default=latest if since else latest + 1)
        self.observed = latest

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

    async def held(self, current: dict[str, str] | None = None) -> bool:
        """The finish gate (`gate.py`): the work is to end and a file this request changed no longer parses. System 2
        goes back to it, told what does not parse and what the request was (Mingbird re-reads the task at its gate).
        Once a request: a second end stands, so a file the user wants that way cannot hold the work forever."""
        if self.gated or not self.settings.finish_gate or not self.rt.wrote:
            return False
        if current is None:
            current = await self.changed()
        broken = await asyncio.to_thread(gate.broken, self.cwd, list(current), self.kept)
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

    def verified(self, jobs: list[Job]) -> list[str]:
        """A cell check describes the workbook that was committed. A later save can supersede it."""
        notes = []
        for job in reversed(jobs):
            if not job.change or not job.change.verified or not job.verified_content:
                continue
            path = self.cwd / job.change.path
            with contextlib.suppress(OSError, RuntimeError):
                if path.resolve().is_relative_to(self.cwd.resolve()) and changes.matches(path, job.verified_content):
                    notes.append(job.change.verified)
                    if len(notes) == 5:
                        break
        return notes[::-1]

    async def receipt(self, current: dict[str, str] | None = None) -> str:
        """System 1's end of the work, from facts only: what changed in this request and the checks run since."""
        if current is None:
            current = await self.changed(observe=True)
        changed = await asyncio.to_thread(self.counted, current)
        mine = [j for j in self.rt.jobs.values() if j.started >= self.rt.request_at and j.result is not None]
        if not changed:
            return ""
        last_edit = max([j.number for j in mine if j.change is not None] + [self.after])
        checks = [
            (j, command)
            for j in sorted(mine, key=lambda j: j.number)
            if j.number >= last_edit and (command := check_command(j))
        ]
        files = ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:12])
        remaining = f" and {len(changed) - 12} more" if len(changed) > 12 else ""
        lines = [f"Changed {files}{remaining}."]
        verified = await asyncio.to_thread(self.verified, mine) if any(j.verified_content for j in mine) else []
        lines.extend(f"- Verified {detail}" for detail in verified)
        if checks:
            lines.append("\nChecks after the last change")
            for j, command in checks[-3:]:
                assert j.result is not None
                failure, tail = outcome(j.result.content)
                mark = "✓" if j.result.status == "ok" and not failure else "✗"
                lines.append(f"- {mark} `{command[:120]}` → {tail[:160]}")
        elif any(j.number > last_edit and j.call.name in ("bash", "py") for j in mine):
            lines.append("\nNo check has completed since the last change.")
        elif not verified or self.rt.check.unchecked:
            lines.append("\nNo command has run since the last change.")
        if self.reviewed[1] is not None:
            lines.append(f"\nSystem 1 read the change against the request: {self.reviewed[1]:.2f} that it resolves it.")
        # Not System 2's latest note: it was written before the calls it came with ran, so the work ended on words of
        # work to come ("Next I'll commit and push to PR 95.", 21 Dec 2026; 1,242 of the 1,530 receipts that quoted
        # one said "I'll", "let me" or the like), and the user waited for a step that had already run.
        return "\n".join(lines)

    async def end(self, decision: Decision) -> None:
        """System 1 ends the work: with its receipt when it chose one and there is one, else System 2's answer."""
        finish = decision.extra.get("finish")
        by_receipt = isinstance(finish, dict) and finish.get("receipt", 0) >= self.settings.threshold
        # Refresh after the decision. Check and report the same set of files,
        # without doing another git status or directory walk in between.
        current = await self.changed(observe=True) if by_receipt else None
        if await self.held(current):
            return
        if current and (receipt := await self.receipt(current)):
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
