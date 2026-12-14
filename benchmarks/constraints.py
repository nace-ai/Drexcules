"""Compare four successive builds on previously inspected test and scope failures."""

import argparse
import csv
import tomllib
from dataclasses import dataclass

from report import LABEL, avg, ratio, score, table, total
from results import HERE, PANELS, Trial, read

PLAN = tomllib.loads((HERE / "constraints.toml").read_text(encoding="utf8"))
NAMES = {"control": "Control", "reminder": "+ Reminder", "summary": "+ Wrapper check", "hold": "+ Edit guard"}
COLUMNS = ["task", "arm", "rep", "test_files", "reminders", "holds", "incomplete"]


@dataclass(frozen=True)
class Evidence:
    trial: Trial
    test_files: int
    reminders: int
    holds: int
    incomplete: int

    @property
    def restricted(self):
        return self.trial.passed and not self.test_files


def design():
    lookup = {task: p for p in ("swe-24", "swe-12", "swe-light") for task in PANELS[p]["tasks"]}
    return [
        (lookup[task], task, model, arm, rep)
        for task, model in PLAN["tasks"].items()
        for arm in PLAN["arms"]
        for rep in range(1, PLAN["repetitions"] + 1)
    ]


def join(trials, evidence):
    keys = design()
    if len(keys) != len(trials) or {t.key for t in trials} != set(keys) or any(t.missing for t in trials):
        raise ValueError("Incomplete or unpriced comparison")
    by = {(t.task, t.arm, t.rep): t for t in trials}
    rows = {}
    with evidence.open(encoding="utf8", newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected evidence format")
        for task, arm, rep, *data in reader:
            t = by.pop((task, arm, int(rep)), None)
            if t is None or len(data) != 4:
                raise ValueError("Unknown or duplicate observation")
            r = Evidence(t, *map(int, data))
            if (
                min(r.test_files, r.reminders, r.holds, r.incomplete) < 0
                or r.reminders > 1
                or (arm == "control" and r.reminders)
                or (arm != "hold" and r.holds)
            ):
                raise ValueError("Impossible observations")
            rows[t.key] = r
    if by:
        raise ValueError("Missing evidence")
    return [rows[k] for k in keys]


def summaries(rows):
    for model in ("sonnet", "ds"):
        for arm, label in NAMES.items():
            subset = [r for r in rows if r.trial.arm == arm and r.trial.model == model]
            trials = [r.trial for r in subset]
            strict = sum(r.restricted for r in subset)
            yield [
                LABEL[model],
                label,
                score(trials)[0],
                strict,
                score(trials)[1],
                ratio(strict, total(trials, "usd"), 2),
                avg(trials, "usd", 5),
                avg(trials, "seconds", 1),
                f"{avg(trials, 's1_requests', 1)} / {avg(trials, 's2_requests', 1)}",
                sum(bool(r.test_files) for r in subset),
                sum(r.reminders for r in subset),
                sum(r.holds for r in subset),
                sum(r.incomplete for r in subset),
            ]


def render(rows):
    yield "# Preserving tests during a repair"
    yield ""
    yield "These seven Verified issues exposed test edits or masked failures during development. We picked them because of prior outcomes. We ran two fresh attempts per configuration on each issue. Six use Sonnet and one uses DeepSeek. This is a diagnostic sample and cannot estimate the effect on new tasks."
    yield ""
    yield "Each build adds one change to the previous one. The control already includes the retry and file-tracking fixes. All builds use the same [evaluation setup](README.md#measurement)."
    yield ""
    descriptions = [
        "Original check behavior.",
        "Once after a failed check following an edit, repeat an explicit constraint to leave tests alone.",
        "Recognize failed test summaries behind shell wrappers even when the outer process exits successfully.",
        "Hold recognized edits to test files when the request explicitly excludes them.",
    ]
    yield from table(
        ["Build", "Revision", "Change"],
        (
            [NAMES[arm], f"[`{rev[:7]}`](https://github.com/nace-ai/callosum/commit/{rev})", description]
            for (arm, rev), description in zip(PLAN["builds"].items(), descriptions, strict=True)
        ),
    )
    yield "## Checks and spending"
    yield ""
    yield "**Restricted** removes official passes with [test file changes](verified.md#did-the-patch-respect-the-request-to-leave-tests-alone). Both efficiency measures include all attempts. Dollars, seconds and System 1 / System 2 request counts are means per attempt. The last four columns count submissions touching test files, reminders, calls held by the edit rule, and zero-exit commands marked as incomplete. Multiple calls can occur in one attempt."
    yield ""
    yield from table(
        [
            "Model",
            "Build",
            "Official",
            "Restricted",
            "Pass/$",
            "Restricted/$",
            "USD",
            "Seconds",
            "Calls",
            "Flagged",
            "Reminders",
            "Holds",
            "Incomplete",
        ],
        summaries(rows),
    )
    yield "## By issue"
    yield ""
    yield "Each cell gives official passes, restricted passes and total cost across the two attempts. A different trajectory need not be caused by the policy. In particular a change may never trigger."
    yield ""

    def cell(task, arm):
        part = [r for r in rows if r.trial.task == task and r.trial.arm == arm]
        return f"{sum(r.trial.passed for r in part)} · {sum(r.restricted for r in part)} · `${sum(r.trial.usd for r in part):.5f}`"

    yield from table(
        ["Task", "Model", *NAMES.values()],
        ([task, LABEL[model], *[cell(task, a) for a in NAMES]] for task, model in PLAN["tasks"].items()),
    )
    yield "[Plan](constraints.toml) · [Trials including tokens](constraints.csv) · [Observations](scope-events.csv)"
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = join(read(HERE / "constraints.csv", check_plan=False), HERE / "scope-events.csv")
    text = "\n".join(render(data))
    path = HERE / "constraints.md"
    if args.check:
        if text != path.read_text(encoding="utf8"):
            raise SystemExit("Outdated scope study")
    else:
        path.write_text(text, encoding="utf8")
    print(len(data), "development attempts")


if __name__ == "__main__":
    main()
