"""Verification belongs to System 1 when the command is already known.

It can rerun a previous test or pick a conventional project check after an edit. The command
is guarded and watched as usual. Its output reaches the shared session without creating
a tool result in the generator's thread.
"""

from __future__ import annotations

import asyncio
import re
import shlex
import time
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import prompts
from callosum.abilities import Ability
from callosum.abilities.checks import (
    CUSTOM_RUNNER,
    PYTEST_FILE,
    SKIP,
    Plan,
    check_command,
    checks_behavior,
    compare_example,
    focused_tests,
    inventory,
    project_check,
    repeatable,
    requested_check,
    requested_edges,
    requested_example,
)
from callosum.abilities.guard.scope import reminder
from callosum.abilities.look.scout import CODE
from callosum.abilities.wiring import declaration_only
from callosum.decisions import Decision
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall
from callosum.state import ago
from callosum.tools import Job, command_of, writes
from callosum.verification import python_input

if TYPE_CHECKING:
    from callosum.runtime import Runtime


class Check(Ability):
    def __init__(self, rt: Runtime, project_rules: str) -> None:
        super().__init__(rt)
        # Share the exact project guidance shown to the writer. It can rule out
        # the conventional runner, but never supply a command to execute.
        self.custom_project = bool(CUSTOM_RUNNER.search(project_rules) or SKIP.search(project_rules))
        self.last_ok = False  # the latest batch's calls all succeeded
        self.unchecked = False  # the latest change has had no command run after it
        self.flagged = self.probed = self.reminded = False
        self.changed = self.observation = False
        self.initial: set[str] = set()  # a project check, as distinct from a repeat
        self.tests: set[str] = set()
        self.since = 0.0
        self.nearby = self.verified = ""
        self.rechecked = False  # System 1 has run a check of its own since System 2's latest change
        self.failed = False  # System 1's latest check of its own failed, and System 2 has not been asked since

    def new_request(self) -> None:
        self.last_ok = self.unchecked = self.rechecked = self.failed = False
        self.flagged = self.probed = self.reminded = False
        self.changed = self.observation = False
        self.tests.clear()
        self.initial.clear()
        self.nearby = self.verified = ""

    def refocus(self, *, steer: bool) -> None:
        if steer:
            self.reminded = False
            self.since = time.monotonic()
            self.nearby = self.verified = ""
            self.tests.clear()
            self.failed = False
        if SKIP.search(self.rt.request):
            self.unchecked = False

    def first_step(self) -> None:
        # Rerunning every pasted example can spend a step on unrelated verification.
        # A reported crash can mask a later one even if the ordinary tests pass.
        request = self.rt.request
        if self.settings.checks != "s1":
            return
        if not requested_example(request):
            if requested_edges(request):
                self.rt.inbox.append(
                    "[callosum] The user requested a before and after comparison. Use one small reproduction "
                    "in the specified environment before editing. Check where the first incorrect value appears "
                    "and include one nearby case that should behave differently. Reuse this check after the fix."
                )
            return
        if re.search(r"\btraceback\s*\(most recent call last\)", request, re.I):
            self.rt.inbox.append(
                "[callosum] Check the full example after the change in one focused command, as requested. "
                "Verify the result even if the first exception disappears."
            )
        elif compare_example(request):
            self.rt.inbox.append(
                "[callosum] The user requested a before and after comparison. Reproduce the issue in the "
                "specified environment before editing. Identify where the behavior first goes wrong. "
                "Reuse the focused check after the change."
            )

    def observed(self, path: str) -> None:
        if PYTEST_FILE.fullmatch(Path(path).name):
            self.tests.add(path)

    async def incomplete(self, moment: str) -> bool:
        """A new option can leave every pre-existing test green. Follow the consumer once."""
        if self.flagged or not self.unchecked or not self.last_ok or self.settings.checks != "s1":
            return False
        if "--" not in self.rt.request:
            return False
        since = max(self.since, self.rt.request_at)
        edits = [j for j in self.rt.jobs.values() if j.started >= since and j.changed]
        if len(edits) != 1:
            return False
        change = edits[0].change
        if change is None or not (lead := await asyncio.to_thread(declaration_only, self.cwd, change, self.rt.request)):
            return False
        self.flagged = True
        self.timeline.add("note", lead)
        self.emit(Decision("wiring", moment, "edit", extra={"evidence": lead}).event())
        self.inbox.append(
            f"[callosum] {lead} Follow the parsed value to its consumer. Complete any missing wiring "
            "for the requested behavior before testing. If already handled elsewhere, leave it alone."
        )
        self.rt.launch("edit")
        return True

    def target_interaction(self, changed: dict[str, str], moment: str) -> None:
        """Before accepting a smoke run for a multi-file change, request one check of actual behavior."""
        if (
            self.probed
            or self.settings.checks != "s1"
            or self.settings.end != "s1"
            or self.unchecked
            or not self.last_ok
            or not self.rt.wrote
            or SKIP.search(self.rt.request)
            or CUSTOM_RUNNER.search(self.rt.request)
        ):
            return
        sources = [p for p, status in changed.items() if status != "D" and Path(p).suffix.lower() in CODE]
        if len(sources) < 2:
            return
        checks = [
            j
            for j in self.rt.jobs.values()
            if j.started >= max(self.since, self.rt.request_at)
            and j.number >= self.rt.finish.after
            and check_command(j)
        ]
        if not checks or any(checks_behavior(j) for j in checks):
            return
        self.probed = True
        self.timeline.add("note", "The command ran. Check the interaction between the changed files once.")
        self.emit(Decision("evidence", moment, "run", extra={"files": len(sources)}).event())
        self.inbox.append(prompts.PROBE)

    async def due(self) -> Plan | None:
        """Reproduce on request, then reuse that check after a successful change."""
        if self.rechecked or self.settings.checks == "off" or SKIP.search(self.rt.request):
            return None
        try:
            if self.rt.steps == 0:
                if self.custom_project:
                    return None
                return await asyncio.to_thread(requested_check, self.cwd, self.rt.request)
            if not (self.unchecked and self.last_ok) or CUSTOM_RUNNER.search(self.rt.request):
                return None
            return await asyncio.to_thread(self.after_edit)
        except (OSError, ValueError, RuntimeError):
            # A project marker can disappear or be a broken link. A check is optional.
            return None

    def after_edit(self) -> Plan | None:
        since = max(self.since, self.rt.request_at)
        changed = [
            str(j.call.arguments.get("path", ""))
            for j in self.rt.jobs.values()
            if j.change is not None and j.started >= since and j.result is not None and j.result.status == "ok"
        ]
        ran = [
            j
            for j in self.rt.jobs.values()
            if j.call.name == "bash"
            and j.started >= since
            and j.attached
            and j.status == "done"
            and j.result is not None
            and not writes(j.call)
            and repeatable(j, self.cwd)
            and (
                j.check is None
                or j.check.directory == "."
                or all((self.cwd / path).resolve().is_relative_to(j.check.folder(self.cwd)) for path in changed)
            )
        ]
        latest = max(ran, key=lambda j: j.number, default=None)
        if latest is not None:
            if latest.elapsed > self.settings.recheck_max_s:
                return None
            if latest.check is not None:
                return Plan(shlex.join(latest.check.argv), latest, directory=latest.check.directory)
            return Plan(command_of(latest), latest)
        if self.custom_project or not changed:
            return None
        tests = focused_tests(changed, self.tests, self.rt.request)
        return project_check(self.cwd, changed, tests)

    def says(self, plan: Plan | None) -> str:
        """Show System 1 exactly which command the check move would run."""
        if self.observation:
            return "\nThe Python command left the project unchanged. Use its result to make the requested change or answer."
        if plan is not None and plan.before_edit:
            return (
                f"\nCheck requested by the user: `{plan.process.describe()}`. Choose check to run it now and see the results "
                "before making any changes. Choose run only when the task requires a different command."
            )
        if plan is not None and plan.previous is None:
            return (
                f"\nThe change has not been tested. The project has a local check: `{plan.process.describe()}`. "
                "System 1 can run this exact command now (check). Use run only if a different command is needed."
            )
        if plan is not None and (check := plan.previous) is not None and check.result is not None:
            how = "it passed" if check.result.status == "ok" else "it failed"
            return (
                f"\nBefore its latest change the agent ran `{command_of(check)[:300]}` ({how}, in "
                f"{ago(check.elapsed)}). No check has passed since the change: System 1 can run that one again (check)."
            )
        if self.verified and self.rechecked and not self.unchecked:
            return f"\n{self.verified} Choose another command only for an outstanding part of the request."
        return "\nNo check has passed since the agent's latest change." if self.unchecked else ""

    async def run(self, plan: Plan) -> None:
        process = plan.process
        call = ToolCall(id=new_id(), name="bash", arguments={"command": process.describe()})
        if plan.previous is None:
            self.initial.add(call.id)
        self.nearby = await asyncio.to_thread(inventory, self.cwd / plan.directory, plan.command)
        self.rechecked = True
        self.counts["check"] = self.counts.get("check", 0) + 1
        await self.rt.start_batch(AssistantMessage(tool_calls=[call]), owner="check", check=process)

    def note(self, job: Job) -> str:
        """What System 2 is told of a check System 1 ran itself."""
        r, command = job.result, command_of(job)[:300]
        if not job.attached or r is None:
            return f"[callosum] The harness is running `{command}` in the background as job #{job.number}."
        how = {"ok": "it passed", "error": "it failed", "refused": "it was held"}[r.status]
        if job.status == "killed":
            how = "it was stopped"
        if r.status == "ok" and self.rt.wrote:
            self.verified = f"After the latest change, `{command}` passed. {self.nearby}".strip()
        label = f"\n{self.nearby}" if self.nearby else ""
        if job.call.id in self.initial:
            return f"[callosum] The harness ran `{command}` ({how} after {ago(job.elapsed)}):\n{r.content}{label}"
        return (
            prompts.CHECKED_NOTE.format(command=command, how=how, elapsed=ago(job.elapsed), content=r.content) + label
        )

    async def observed_only(self, batch: list[Job]) -> bool:
        """A heredoc can be an experiment. Before the first change, verify the worktree.

        This comparison happens after the guarded command has completed. Never
        use it for permission, replay or to waive a previous edit's check.
        """
        if self.changed or self.settings.checks != "s1" or len(batch) != 1:
            return False
        job = batch[0]
        if not job.attached or job.status != "done" or job.call.name != "bash":
            return False
        if self.rt.finish.before[0] == "none" or not python_input(command_of(job)):
            return False
        return await asyncio.to_thread(self.rt.finish.changes) == self.rt.finish.before

    async def settled(self, batch: list[Job]) -> None:
        """A step's calls have ended: did they all pass, did a check of System 1's own fail, is the change checked."""
        self.last_ok = all(j.result is not None and j.result.status == "ok" for j in batch if j.attached)
        self.failed = any(j.owner == "check" and j.attached and not self.last_ok for j in batch)
        self.observation = False
        if any(j.changed for j in batch):
            self.verified = ""
            if await self.observed_only(batch):
                self.observation = True
                self.rt.wrote = False
                return
            self.changed = True
        self.note_unchecked()
        # Preserve the user's scope when a changed behavior breaks an existing
        # assertion. Use the next scheduled generation, at most once.
        if (
            self.changed
            and not self.reminded
            and not self.last_ok
            and any(j.result and j.result.status == "error" and checks_behavior(j) for j in batch)
            and not SKIP.search(self.rt.pending_request)
            and (protected := self.rt.guard.protected_tests)
        ):
            self.reminded = True
            note = reminder(protected)
            self.inbox.append("[callosum] " + note)
            self.timeline.add("note", note)
            self.emit(Decision("scope", "failed check after change", "remind").event())

    def note_unchecked(self) -> None:
        """A change no command has run after is not checked: headless, System 1 is not offered the end of the work
        until one has, and it runs the check itself or has System 2 write it (the run cue then says so). (Sonnet, 15
        Nov 2026: after a change alone, System 2 wrote its answer in 0.5 steps a run, System 1 sent it back to check,
        and the answer was written for nothing.)"""
        if self.settings.checks == "off" or SKIP.search(self.rt.request):
            return
        # A verified cell patch covers exactly itself. It cannot clear a
        # pending verification for an earlier code edit in the same batch.
        changes = [i for i, j in enumerate(self.rt.batch) if j.changed and not (j.change and j.change.verified)]
        ran = [
            i
            for i, j in enumerate(self.rt.batch)
            if check_command(j) and j.result is not None and j.result.status == "ok"
        ]
        if changes and not any(i >= changes[-1] for i in ran):
            self.unchecked = True
        elif ran:
            self.unchecked = False
