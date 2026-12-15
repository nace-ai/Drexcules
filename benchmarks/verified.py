"""Check the Verified grader summaries and compare file sets among attempts at the same issue."""

import argparse
import csv
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from report import LEDGER_LABEL, SUITES, table
from results import ALL_ARMS, FOLLOWUP, HERE, Trial, measured, read

RELAY = re.compile(r"(?:^|[\s;&|])swe-exec(?:\s|$)")


def bridge_times(events, *, pi: bool):
    """Time completed shell calls mentioning the test bridge, including startup and other commands."""
    # A call whose end precedes another start cannot overlap it. Track the
    # largest sum of disjoint durations without aligning the two agents' clocks.
    pending = {}
    disjoint = 0.0
    checks = 0
    times = []
    start, end, key = (
        ("tool_execution_start", "tool_execution_end", "toolCallId") if pi else ("tool_start", "tool_done", "id")
    )
    for event in events:
        if event["type"] == start and not event.get("held"):
            if event["toolName" if pi else "name"] != "bash":
                continue
            command = event["args"].get("command", "") if pi else event["summary"]
            if RELAY.search(command):
                if event[key] in pending:
                    raise ValueError("Duplicate active shell ID")
                pending[event[key]] = disjoint, not pi and event.get("owner") == "check"
        elif event["type"] == end and event[key] in pending:
            prior, check = pending.pop(event[key])
            seconds = event["durationMs"] / 1000 if pi else event["elapsed"]
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid shell duration")
            times.append(seconds)
            checks += check
            disjoint = max(disjoint, prior + seconds)
    return len(times), max(times, default=0.0), checks, round(disjoint, 6), round(math.fsum(times), 6)


def initial_reads(events):
    """Explicit controller excerpts, excluding names in search lists and later generator-directed reads."""
    for e in events:
        if e["type"] == "s2_start":
            break
        if e["type"] == "scout" or (e["type"] == "look" and e.get("by") == "s1"):
            yield from e.get("shown", [])


def before_generation(events):
    return {r["path"].removeprefix("./") for r in initial_reads(events)}


def reference_lines(patch: str) -> dict[str, set[int]]:
    """After grading only. Map a Verified unified diff to original line numbers, excluding context."""
    lines = defaultdict(set)
    path = None
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            path = None
            continue
        if path is None:
            if line.startswith("--- a/"):
                path = line[6:]
                old = None
            continue
        if line.startswith("@@ "):
            hunk = re.match(r"@@ -(\d+)(?:,(\d+))? \+", line)
            if not hunk:
                raise ValueError("Expected a unified diff hunk")
            old = int(hunk[1]) + (hunk[2] == "0")
            replacing = False
        elif old is not None:
            if line.startswith("-"):
                lines[path].add(old)
                replacing = True
            elif line.startswith(" "):
                replacing = False
            if line.startswith("+") and not replacing:
                # Insertions fall between lines. Either neighbour is sufficient.
                lines[path].update((max(1, old - 1), old))
            elif line.startswith((" ", "-")):
                old += 1
    return dict(lines)


def overlap(reads, lines: dict[str, set[int]]) -> bool:
    """An added line can be adjacent to an excerpt. A matching filename alone is insufficient."""
    return any(r["start"] <= line <= r["end"] for r in reads for line in lines.get(r["path"].removeprefix("./"), ()))


def test_path(path: str) -> bool:
    """A fixed name-based audit of submitted Python patches, independent of the controller."""
    folders = Path(path).parts[:-1]
    name = Path(path).name
    return (
        "tests" in folders
        or name in ("tests.py", "test.py", "conftest.py")
        or bool(re.fullmatch(r"(?:test_.*|.*_test)\.py", name))
    )


def file_ids(text):
    if not text:
        return frozenset()
    ids = text.split()
    if len(set(ids)) != len(ids) or not all(re.fullmatch("p[1-9][0-9]*", p) for p in ids):
        raise ValueError("Invalid issue-local file list")
    return frozenset(ids)


@dataclass(frozen=True)
class Submission:
    trial: Trial
    changed: frozenset[str]
    opened: frozenset[str]
    applied: bool
    unfixed: int
    regressions: int
    tests: frozenset[str] = frozenset()
    reference: frozenset[str] = frozenset()
    hit: bool = False
    bridge_calls: int = 0
    longest_bridge_s: float = 0.0
    bridge_checks: int = 0
    disjoint_bridge_s: float = 0.0
    sum_bridge_s: float = 0.0

    @property
    def bridge_upper(self):
        return min(self.trial.seconds, self.sum_bridge_s)

    def validate(self):
        if (
            not 0 <= self.bridge_checks <= self.bridge_calls
            or (self.trial.arm == "pi" and self.bridge_checks)
            or not 0 <= self.longest_bridge_s <= self.disjoint_bridge_s <= self.sum_bridge_s
            or self.disjoint_bridge_s > self.trial.seconds + 0.01
            or self.sum_bridge_s > self.longest_bridge_s * self.bridge_calls + 1e-6
            or (not self.bridge_calls and self.longest_bridge_s)
        ):
            raise ValueError(f"Inconsistent shell timings for {self.trial.key}")
        if self.hit and not self.opened & self.reference:
            raise ValueError("Source overlap requires a matching file")
        if not self.tests <= self.changed:
            raise ValueError("Test paths missing from the submission")
        if self.trial.arm == "pi" and self.opened:
            raise ValueError("pi has no System 1 file reads")
        if min(self.unfixed, self.regressions) < 0 or (self.applied and not self.changed):
            raise ValueError("Invalid patch or test counts")
        if self.trial.passed and (not self.applied or self.unfixed or self.regressions):
            raise ValueError(f"Inconsistent official result for {self.trial.key}")


def load(path: Path, trials):
    remaining = {t.key: t for t in trials if t.panel.startswith("swe-")}
    rows = []
    references = {}
    with path.open(encoding="utf8", newline="") as f:
        for line in csv.DictReader(f):
            key = line["panel"], line["task"], line["model"], line["arm"], int(line["rep"])
            if key not in remaining or line["applied"] not in ("0", "1"):
                raise ValueError(f"Unknown or duplicate grade {key}")
            target = file_ids(line["reference"])
            if line["hit"] not in ("0", "1") or references.setdefault(key[1], target) != target:
                raise ValueError(f"Inconsistent reference metadata for {key}")
            row = Submission(
                remaining.pop(key),
                file_ids(line["changed"]),
                file_ids(line["opened"]),
                line["applied"] == "1",
                int(line["fail_to_pass_failed"]),
                int(line["pass_to_pass_failed"]),
                file_ids(line["test_files"]),
                target,
                line["hit"] == "1",
                int(line["bridge_calls"]),
                float(line["longest_bridge_s"]),
                int(line["bridge_checks"]),
                float(line["disjoint_bridge_s"]),
                float(line["sum_bridge_s"]),
            )
            row.validate()
            rows.append(row)
    if remaining:
        raise ValueError(f"Missing grade {next(iter(remaining))}")
    flagged = defaultdict(set)
    for row in rows:
        flagged[row.trial.task].update(row.tests)
    for row in rows:
        if flagged[row.trial.task] & row.changed != row.tests:
            raise ValueError("Inconsistent test file labels across submissions")
    return rows


def category(row, successes):
    """Disjoint file-set comparisons. Never consult a reference patch."""
    if not row.changed:
        return "empty"
    if not successes:
        return "unresolved"
    if row.changed in successes:
        return "same"
    if all(row.changed < files for files in successes):
        return "subset"
    return "different"


def rows_by_panel(rows):
    for title, panels in SUITES.items():
        if not panels[0].startswith("swe-"):
            continue
        part = [r for r in rows if r.trial.panel in panels]
        for model in sorted({r.trial.model for r in part}):
            for arm in ALL_ARMS:
                group = [r for r in part if r.trial.model == model and r.trial.arm == arm]
                if group:
                    yield [title, LEDGER_LABEL[model], LEDGER_LABEL[arm]], group


def disagreements(rows):
    """Locate Drexon losses on matched attempts. The three diagnostics can overlap."""
    index = {r.trial.key: r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate Verified attempt")
    for labels, part in rows_by_panel(rows):
        if part[0].trial.arm != FOLLOWUP["arm"]:
            continue
        for arm in ("pi", "baseline"):
            losses = []
            wins = both = 0
            for r in part:
                panel, task, model, _, rep = r.trial.key
                other = index.get((panel, task, model, arm, rep))
                if other is None:
                    raise ValueError(f"Missing {arm} comparison for {r.trial.key}")
                if r.trial.passed and other.trial.passed:
                    both += 1
                elif r.trial.passed:
                    wins += 1
                elif other.trial.passed:
                    losses.append(r)
            yield [
                *labels[:2],
                LEDGER_LABEL[arm],
                both,
                wins,
                len(losses),
                len(part) - both - wins - len(losses),
                sum(r.hit for r in losses),
                sum(bool(r.changed & r.reference) for r in losses),
                sum(bool(r.trial.receipts) for r in losses),
            ]


def regrades(path: Path, ledgers: dict[str, list[Trial]]):
    """Check one-to-one references to original submissions, without needing the private patches."""
    scores = {(name, *t.key): t.passed for name, trials in ledgers.items() for t in trials}
    counts = Counter()
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        if next(reader, None) != ["source", "panel", "task", "model", "arm", "rep", "passed", "bytes", "patch_sha256"]:
            raise ValueError("Unknown regrade columns")
        for name, panel, task, model, arm, rep, passed, size, digest in reader:
            key = (name, panel, task, model, arm, int(rep))
            if scores.pop(key, None) != int(passed):
                raise ValueError(f"Unknown, duplicated or mismatched regrade {key}")
            if int(size) <= 0 or not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError(f"Invalid patch metadata for {key}")
            counts[name] += 1
    return counts


def audit(rows, rechecked=None):
    solved = defaultdict(list)
    for row in rows:
        if row.trial.passed:
            solved[row.trial.task, row.trial.model].append(row.changed)
    yield "# Diagnosing Verified failures"
    yield ""
    yield "A passing local check can miss required behavior. These [grader summaries](verdicts.csv) cover every primary and follow-up Verified attempt. Frozen is `e5003e8`. Drexon is the later build used in the README. The first comparisons use submitted paths and official outcomes. A separate check at the end compares initial reads with the reference change after grading."
    yield ""
    if rechecked:
        yield "## Grader startup failures"
        yield ""
        yield "The grader failed to start during local image cleanup. We resubmitted the saved patches to the official grader without running the agent again. Each result counts once in its original ledger."
        yield ""
        yield from table(
            ["Ledger", "Regraded"], ([f"[{name}.csv]({name}.csv)", rechecked[name]] for name in sorted(rechecked))
        )
        yield "The offline check matches the [regrade log](regrades.csv) to attempt IDs and pass labels and validates the metadata format. Only the runner had the original patch bytes to verify the SHA-256 digests."
        yield ""
    yield "## Official tests"
    yield ""
    yield "The final four columns count attempts. **Unfixed** means at least one test in `FAIL_TO_PASS` still failed. **Regression** means at least one `PASS_TO_PASS` test failed. **Both** separates failures of both kinds. **Other** includes empty or rejected patches and failures without those test results."
    yield ""

    def outcomes():
        for labels, part in rows_by_panel(rows):
            failed = [r for r in part if not r.trial.passed]
            reasons = Counter((bool(r.unfixed), bool(r.regressions)) for r in failed)
            yield [
                *labels,
                len(part),
                len(failed),
                reasons[True, False],
                reasons[False, True],
                reasons[True, True],
                reasons[False, False],
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Attempts", "Failed", "Unfixed", "Regression", "Both", "Other"], outcomes()
    )
    yield "## Time spent in test environments"
    yield ""
    yield "The test bridge runs commands in the project’s container. These retrospective counts use"
    yield "[completed shell calls](reproduce.md#timing-the-test-bridge) that mention `swe-exec`."
    yield "They include setup, failures and other work in the same shell call. A call can run a"
    yield "reproduction, a test suite or neither. The grader runs separately."
    yield ""
    yield "With bridge and ≥60 s count attempts, the latter with at least one such call lasting"
    yield "a minute. Max s is the longest single call. Wall s and Pass describe the entire attempt"
    yield "containing it. Calls may overlap with model requests. All timings stay in the comparison."
    yield ""

    def longest_calls():
        for labels, part in rows_by_panel(rows):
            used = [r for r in part if r.bridge_calls]
            longest = max(used, key=lambda r: r.longest_bridge_s, default=None)
            yield [
                *labels,
                len(part),
                len(used),
                sum(r.longest_bridge_s >= 60 for r in used),
                f"{longest.longest_bridge_s:.2f}" if longest else "—",
                f"{longest.trial.seconds:.2f}" if longest else "—",
                ("Yes" if longest.trial.passed else "No") if longest else "—",
                f"`{longest.trial.task}` ({longest.trial.rep})" if longest else "—",
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Attempts", "With bridge", "≥60 s", "Max s", "Wall s", "Pass", "Issue (repeat)"],
        longest_calls(),
    )
    yield "### How much wall time included a bridge call?"
    yield ""
    yield "All attempts count, including those with no bridge call. **S1 checks** counts completed"
    yield "bridge calls marked as controller checks. The other calls include generator-written commands."
    yield "When two calls might overlap, we give a [range](reproduce.md#timing-the-test-bridge)."
    yield "The last column subtracts bridge time from wall time. Some generation and decisions can"
    yield "happen during a shell call. Removing the check could also change the fix or trigger more work."
    yield "We cannot infer the time saving from skipping checks."
    yield ""

    def span(low, high, n):
        values = (f"{low / n:.2f}", f"{high / n:.2f}")
        return values[0] if values[0] == values[1] else "–".join(values)

    def bridge_share():
        for labels, part in rows_by_panel(rows):
            count = len(part)
            wall = math.fsum(r.trial.seconds for r in part)
            low = math.fsum(r.disjoint_bridge_s for r in part)
            high = math.fsum(r.bridge_upper for r in part)
            yield [
                *labels,
                sum(r.bridge_calls for r in part),
                sum(r.bridge_checks for r in part),
                f"{wall / count:.2f}",
                span(low, high, count),
                span(wall - high, wall - low, count),
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Calls", "S1 checks", "Mean wall s", "During s", "Outside s"], bridge_share()
    )
    yield "## Which failures differed between agents?"
    yield ""
    yield "Pair each Drexon attempt with the same issue, generator and repetition from the named control."
    yield "The first four counts partition the pairs by which agents passed. The last three count"
    yield "overlapping observations on **control-only passes**, where Drexon failed."
    yield ""
    yield "* **Read** counts initial [line matches](#did-the-first-lookup-reach-the-reference-change)."
    yield "* **Edited** counts Drexon patches touching a file from the reference change. Different edits in"
    yield "  the same file qualify."
    yield "* **Receipt** counts Drexon attempts that returned a local change summary. This can happen"
    yield "  after a check that only covers part of the behavior."
    yield ""
    yield "Repeated attempts can disagree even with the same agent. The pairing does not control model"
    yield "sampling. Neither a missed line nor a receipt establishes why a patch failed."
    yield ""
    yield from table(
        ["Panel", "Model", "Control", "Both", "Drexon only", "Control only", "Neither", "Read", "Edited", "Receipt"],
        disagreements(rows),
    )
    yield "## Did the patch respect the request to leave tests alone?"
    yield ""
    yield "The [task wrapper](verified-prompt.txt) requests minimal changes to non-test files. The official grader can accept a submission that also changes a test. **Restricted** counts only official passes with no flagged path. Both efficiency columns charge every attempt, including the ones with flagged files."
    yield ""
    yield "We [flag](verified.py) any submitted path under a `tests` directory or named `test.py`, `tests.py`, `conftest.py`, `test_*.py` or `*_test.py`. This heuristic can include fixtures or new tests and miss other test code. It uses the paths recorded by the grader, so it cannot see temporary changes or every possible rename. It does not assess intent."
    yield ""

    def sensitivity():
        for labels, part in rows_by_panel(rows):
            passes = sum(r.trial.passed for r in part)
            changed = [r for r in part if r.tests]
            restricted = passes - sum(r.trial.passed for r in changed)
            spent = sum(r.trial.usd for r in part)
            yield [
                *labels,
                len(part),
                len(changed),
                passes - restricted,
                passes,
                restricted,
                f"{passes / spent:.2f}" if spent else "—",
                f"{restricted / spent:.2f}" if spent else "—",
            ]

    yield from table(
        [
            "Panel",
            "Model",
            "Agent",
            "Attempts",
            "Flagged",
            "Flagged passes",
            "Official",
            "Restricted",
            "Official / $",
            "Restricted / $",
        ],
        sensitivity(),
    )
    yield "## Did the agent edit the same files as a passing attempt?"
    yield ""
    yield "Compare a failed submission to all passing attempts on that issue with the same generator, across agents and repeats. **Empty** means no submitted files. **Unresolved** means a nonempty submission with no successful peer. **Same** matches a passing file set exactly. **Subset** is a strict subset of every passing set. **Different** covers the remaining nonempty patches."
    yield ""
    yield "Matching files does not imply matching edits. An omitted file may be incidental. These groups locate cases for inspection and cannot establish why a patch failed."
    yield ""

    def paths():
        for labels, part in rows_by_panel(rows):
            counts = Counter(category(r, solved[r.trial.task, r.trial.model]) for r in part if not r.trial.passed)
            yield [
                *labels,
                counts.total(),
                *(counts[k] for k in ("empty", "unresolved", "same", "subset", "different")),
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Failed", "Empty", "Unresolved", "Same", "Subset", "Different"], paths()
    )
    yield "## What System 1 opened before the first generation"
    yield ""
    yield "For each nonempty submission, compare the files in its patch with the excerpts System 1 showed before the first generation. A filename alone does not count. Later lookups and the contents of generated commands are excluded. pi has no corresponding controller, so it is omitted."
    yield ""

    def opened():
        for labels, part in rows_by_panel(rows):
            if part[0].trial.arm == "pi":
                continue
            patches = [r for r in part if r.changed]
            all_files = [r for r in patches if r.changed <= r.opened]
            yield [
                *labels,
                len(patches),
                sum(bool(r.changed & r.opened) for r in patches),
                len(all_files),
                sum(not r.trial.passed for r in all_files),
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Patches", "Any opened", "All opened", "All opened but failed"], opened()
    )
    yield "This measures overlap with what the agent eventually changed. It cannot measure recall of a correct solution. New files cannot be opened in advance. File IDs in the CSV are local to one issue. The same path has the same ID across all its attempts. `opened` uses [before_generation](verified.py), and `changed` comes from the grader's patch headers."
    yield ""

    yield ""
    yield "## Did the first lookup reach the reference change?"
    yield ""
    yield "After grading we compared the same early excerpts with the existing files in the dataset’s `patch` column. The agent never receives that patch. We count a hit when an excerpt includes a removed or replaced line or touches either side of a pure insertion in the original source. Unchanged context alone does not count. The test patch is excluded."
    yield ""
    yield "All attempts count, including empty submissions. File and line counts are attempts with at least one matching path or line. The last two columns separate passing and failing attempts with no initial line match. pi has no System 1 lookup."
    yield ""

    def overlaps():
        for labels, part in rows_by_panel(rows):
            if part[0].trial.arm == "pi":
                continue
            yield [
                *labels,
                len(part),
                sum(bool(r.opened & r.reference) for r in part),
                sum(r.hit for r in part),
                *(
                    sum(r.trial.passed == passed and r.hit == hit for r in part)
                    for hit in (True, False)
                    for passed in (1, 0)
                ),
            ]

    yield from table(
        ["Panel", "Model", "Agent", "Attempts", "File", "Line", "Hit, pass", "Hit, fail", "Miss, pass", "Miss, fail"],
        overlaps(),
    )
    yield "A successful repair can take a different approach, or obtain the relevant code later. Problems with distinctive names may also be easier to solve. These counts describe where the search landed, without establishing the effect of search on success. [Recompute from traces](reproduce.md#comparing-initial-reads-after-grading)."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    trials = measured()
    rows = load(HERE / "verdicts.csv", trials)
    sources = {
        "trials": [t for t in trials if t.arm != FOLLOWUP["arm"] and t.panel.startswith("swe-")],
        "followup": [t for t in trials if t.arm == FOLLOWUP["arm"] and t.panel.startswith("swe-")],
        **{name: read(HERE / f"{name}.csv", check_plan=False) for name in ("constraints", "experiments", "pilots")},
    }
    report = "\n".join(audit(rows, regrades(HERE / "regrades.csv", sources)))
    out = HERE / "verified.md"
    if args.check:
        if report != out.read_text(encoding="utf8"):
            raise SystemExit("Stale Verified diagnostics. Run python benchmarks/verified.py")
    else:
        out.write_text(report, encoding="utf8")


if __name__ == "__main__":
    main()
