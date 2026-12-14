"""Document the Terminal-Bench cutoff and unfinished work without imputing grades."""

import argparse
import csv
import math

from report import LEDGER_LABEL, table, total
from results import ARMS, DREX, HERE, PLAN, TERMINAL, comparable, expected, group, planned, read


def stopped(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    keys = {(r["group"], r["task"], r["model"], r["arm"], int(r["rep"])) for r in rows}
    if len(rows) != 3 or keys != {
        ("primary", "cad-model", "ds", "candidate", 1),
        ("additional", "roy-polymorph-cn", "ds", "early", 1),
        ("additional", "roy-polymorph-cn", "ds", "early", 2),
    }:
        raise ValueError("Invalid list of interrupted attempts")
    for r in rows:
        for k in (
            "observed_s",
            "s2_usd",
            "s1_requests",
            "s2_requests",
            "s1_input",
            "s2_input",
            "s1_output",
            "s2_output",
        ):
            value = float(r[k]) if k in ("observed_s", "s2_usd") else int(r[k])
            if value <= 0 or not math.isfinite(value):
                raise ValueError(f"Invalid interrupted usage for {k}")
    return rows


def coverage(trials):
    def cell(rows):
        if not rows:
            return "—"
        return f"{sum(t.passed for t in rows)}/{len(rows)}"

    per_task = group(trials, "task", "arm")
    for task, arms in TERMINAL.items():
        yield [
            f"`{task}`",
            "Yes" if set(arms) == set(ARMS) else "No",
            *(cell(per_task.get((task, arm), [])) for arm in ARMS),
        ]


def report(data, interrupted):
    trials = [r for r in data if r.panel.startswith("tb-")]
    if sorted(t.key for t in trials) != sorted(k for k in expected() if k[0].startswith("tb-")):
        raise ValueError("Completed attempts disagree with cutoff")
    matched = comparable(trials)
    unmatched = [r for r in trials if r not in matched]
    target = sum(k[0].startswith("tb-") for k in planned())
    cut = PLAN["terminal_cutoff"]
    yield "# Terminal-Bench 4.1 ended early"
    yield ""
    yield (
        f"Collection stopped by request at {cut['stopped_utc']} after **{len(trials)} of {target}** primary attempts "
        f"received grades. The four-way comparison contains **{len(matched)} attempts on "
        f"{len({r.task for r in matched})} tasks**. The queues ran in different orders. "
        "This intersection is a small, nonrandom sample. It cannot establish overall benchmark performance."
    )
    yield ""
    yield (
        "The [original plan](plan.toml) includes all 16 tasks. The cutoff section records exactly which builds "
        "finished each. Every reported build completed both generators and all planned repetitions of that task. "
        "Frozen refers to `e5003e8`. There are no measurements of the later build. The table combines generators only to show coverage. Each entry is passes over attempts. "
        "A dash means there was no grade. The [matched report](measurements.md#terminal-bench-partial-credit) "
        "separates generators and includes the verifier fractions."
    )
    yield ""
    yield from table(["Task", "Compared", *(LEDGER_LABEL[a] for a in ARMS)], coverage(trials))
    yield "## Accounting for the cutoff"
    yield ""
    yield "All graded primary attempts stay in the [trial ledger](trials.csv) and [gateway audit](routing.md). Only complete four-way groups contribute to performance comparisons. Summed wall seconds can overlap."
    yield ""
    yield from table(
        [
            "Primary group",
            "Attempts",
            "Model USD",
            "Wall s",
            "S1 requests",
            "S2 requests",
            "S1 input",
            "S1 output",
            "S2 input",
            "S2 output",
        ],
        (
            [
                name,
                len(rows),
                f"{total(rows, 'usd'):.5f}",
                f"{total(rows, 'seconds'):.1f}",
                *(
                    f"{int(total(rows, k)):,}"
                    for k in ("s1_requests", "s2_requests", "s1_input", "s1_output", "s2_input", "s2_output")
                ),
            ]
            for name, rows in [("Matched", matched), ("Unmatched", unmatched)]
        ),
    )
    yield (
        "Three [interrupted attempts](interrupted.csv) have no verifier result. We count their observed model usage "
        "separately. Two generation receipts recovered missing usage from interrupted streams. Observed seconds measure "
        "the interval from the first model request through the last response at the gateway. All three used DeepSeek. "
        "The additional attempts used `--done-sure 0.5` on the release build."
    )
    yield ""

    def charge(r):
        return float(r["s2_usd"]) + int(r["s1_input"]) * DREX / 1e6

    yield from table(
        ["Group", "Task", "Agent", "Repeat", "Observed s", "S1 requests", "S2 requests", "Model USD"],
        (
            [
                r["group"],
                r["task"],
                LEDGER_LABEL.get(r["arm"], "Frozen 0.5"),
                r["rep"],
                r["observed_s"],
                r["s1_requests"],
                r["s2_requests"],
                f"{charge(r):.7f}",
            ]
            for r in interrupted
        ),
    )
    yield (
        f"Interrupted work cost ${math.fsum(map(charge, interrupted)):.6f}. None enters a pass rate or cost comparison. "
        "We also kept the [completed experiments](ablations.md) on the earlier candidate’s stopping policies "
        "and three pairs with and without context compaction. The proposed image and extended stopping panels "
        "did not complete. [Pilot results](development.md) stay separate."
    )
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = "\n".join(report(read(), stopped(HERE / "interrupted.csv")))
    output = HERE / "terminal.md"
    if args.check:
        if output.read_text(encoding="utf-8") != result:
            raise SystemExit("Regenerate terminal.md with python benchmarks/terminal.py")
    else:
        output.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
