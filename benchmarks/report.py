"""Recompute the matched comparisons from trials.csv. No network or model keys required."""

import argparse
import itertools
import math
import random
from collections.abc import Iterable, Iterator
from statistics import mean, median

from breakdown import additional
from results import ARMS, HERE, PANELS, Trial, comparable, group, latest, measured

LABEL = {
    "current": "Callosum",
    "revised": "Revised",
    "candidate": "Candidate",
    "baseline": "Previous",
    "pi": "pi",
    "ds": "DeepSeek",
    "sonnet": "Sonnet",
}
# The wide comparison uses latest() and keeps the frozen Terminal-Bench results.
# Reports reading raw ledgers must distinguish the two revisions even when both occur.
LEDGER_LABEL = {**LABEL, "current": "Frozen", "revised": "Callosum"}
DRAWS = 5_000
SEED = 20261214
SUITES = {
    "Everyday coding": ("code",),
    "Code location": ("locr", "loc2"),
    "Reworded prompts": ("reword",),
    "Company drive": ("doc", "doc2"),
    "Document edits": ("edits",),
    "Papers, cold": ("bigh",),
    "Papers, preindexed": ("bighw",),
    "Verified, original 36": ("swe-24", "swe-12"),
    "Verified, 13 harder searches": ("swe-light",),
    "Verified, additional 24": ("swe-extra",),
    "Terminal-Bench 4.1, partial": ("tb-fast", "tb-ext"),
}


def table(headers, rows) -> Iterator[str]:
    yield "| " + " | ".join(headers) + " |"
    yield "| " + " | ".join("---" for _ in headers) + " |"
    for row in rows:
        if len(row) != len(headers):
            raise ValueError(row)
        yield "| " + " | ".join(map(str, row)) + " |"
    yield ""


def total(rows, column):
    return math.fsum(getattr(t, column) for t in rows)


def avg(rows, column, digits=2):
    return f"{total(rows, column) / len(rows):,.{digits}f}"


def ratio(numerator, denominator, digits=1):
    return f"{numerator / denominator:,.{digits}f}" if denominator else "—"


def score(rows):
    passed = sum(t.passed for t in rows)
    return [
        f"{passed}/{len(rows)}",
        ratio(passed, total(rows, "usd"), 2),
        avg(rows, "usd", 5),
        avg(rows, "seconds", 1),
        f"{median(t.seconds for t in rows):.1f}",
    ]


def paired(
    rows: list[Trial], other: str, draws: int = DRAWS, *, reference: str = "current", cost: str = "usd"
) -> list[str]:
    """One draw samples task IDs with replacement inside each panel, keeping whole matched attempts."""
    if len({r.model for r in rows}) != 1:
        raise ValueError("Pair exactly one model at a time")
    pairs = {}
    for (panel, task, rep), attempts in group(rows, "panel", "task", "rep").items():
        arms = {t.arm: t for t in attempts}
        if len(arms) != len(attempts) or reference not in arms or other not in arms:
            raise ValueError(f"Unpaired task {panel}/{task}/{rep}")
        pairs.setdefault(panel, {}).setdefault(task, []).append((arms[reference], arms[other]))
    # Counts are constant across draws since each panel has its own fixed repeat count.
    strata = []
    for tasks in pairs.values():
        if len({len(attempts) for attempts in tasks.values()}) != 1:
            raise ValueError("Unbalanced attempts inside panel")
        strata.append(
            [
                tuple(
                    sum(getattr(t[side], key) for t in attempts)
                    for key in ("passed", cost, "seconds")
                    for side in (0, 1)
                )
                for attempts in tasks.values()
            ]
        )
    n = sum(len(a) for tasks in pairs.values() for a in tasks.values())

    def delta(sample):
        hits, base_hits, usd, base_usd, wall, base_wall = map(sum, zip(*sample, strict=True))
        return (
            100 * (hits - base_hits) / n,
            hits / usd - base_hits / base_usd,
            100 * (usd / base_usd - 1),
            100 * (wall / base_wall - 1),
        )

    observed = delta(itertools.chain.from_iterable(strata))
    rng = random.Random(SEED)
    sims = [delta(s[int(rng.random() * len(s))] for s in strata for _ in s) for _ in range(draws)]
    result = []
    for value, sim in zip(observed, zip(*sims, strict=True), strict=True):
        sim = sorted(sim)
        lo, hi = sim[int(draws * 0.025)], sim[math.ceil(draws * 0.975) - 1]
        result.append(f"{value:+.1f} [{lo:+.1f}, {hi:+.1f}]")
    return result


def by_model(data, suites):
    for title, panels in suites.items():
        subset = [r for r in data if r.panel in panels]
        for (model,), rows in group(subset, "model").items():
            yield title, LABEL[model], rows


def cells(data, suites=SUITES):
    for title, model, rows in by_model(data, suites):
        arms = group(rows, "arm")
        for arm in ARMS:
            yield [title, model, LABEL[arm]], arms[(arm,)]


def deltas(data):
    for title, model, rows in by_model(data, SUITES):
        for other in ARMS[1:]:
            yield [title, model, LABEL[other], *paired(rows, other)]


def interactions(data):
    for task, metric in [("status", "answer_s"), ("steer", "react_s"), ("hang", "seconds"), ("add_info", "seconds")]:
        for (model,), rows in group((r for r in data if r.task == task), "model").items():
            for (arm,), trials in group(rows, "arm").items():
                times = [getattr(t, metric) for t in trials if t.passed and getattr(t, metric) is not None]
                yield [
                    task,
                    LABEL[model],
                    LABEL[arm],
                    score(trials)[0],
                    len(times),
                    f"{median(times):.2f}" if times else "—",
                ]


def versions(data: list[Trial]) -> Iterable[str]:
    """Compare all scheduled attempts of both versions, including any decline."""
    yield "## What changed since the frozen run"
    yield ""
    yield "Each row compares the frozen Callosum build (`current` in [trials.csv](trials.csv))"
    yield "with the revised defaults (`revised` in [followup.csv](followup.csv)). We keep failures"
    yield "in both runs. The follow-up covers every planned attempt outside Terminal-Bench."
    yield "Changes can reflect model responses, caches and server load as well as the code."
    yield ""
    rows = [t for t in data if t.arm in ("revised", "current") and not t.panel.startswith("tb-")]

    def changes():
        for name, model, part in by_model(rows, SUITES):
            sets = group(part, "arm")
            before, after = sets["current",], sets["revised",]
            shown = [[*score(t)[:4], avg(t, "s1_requests", 1), avg(t, "s2_requests", 1)] for t in (before, after)]
            yield [name, model, *[" → ".join(v) for v in zip(*shown, strict=True)]]

    yield "Values show frozen → revised. Dollars, seconds and requests are means per attempt."
    yield ""
    yield from table(["Workload", "Model", "Pass", "Pass/$", "USD", "Seconds", "S1 requests", "S2 requests"], changes())
    yield "The differences below subtract the frozen build from the revision. Estimated uncertainty follows the same paired procedure as above."
    yield ""
    yield from table(
        ["Workload", "Model", "Pass Δ (points)", "Passes/$ Δ", "Cost Δ (%)", "Time Δ (%)"],
        ([name, model, *paired(part, "current", reference="revised")] for name, model, part in by_model(rows, SUITES)),
    )


def report(data: list[Trial]) -> Iterable[str]:
    measured_versions = data if any(t.arm == "revised" for t in data) else []
    data = comparable(latest(data) if measured_versions else data)
    yield "# Trial measurements"
    yield ""
    yield "Rebuild with `python benchmarks/report.py`. See the [method](README.md) and [individual attempts](trials.csv)."
    yield ""
    if measured_versions:
        yield "Callosum uses the [revised defaults](followup.csv) **except on Terminal-Bench**, which uses the frozen `e5003e8` run. The [version comparison](#what-changed-since-the-frozen-run) keeps both runs separate. The controls are shared."
    else:
        yield "Callosum uses the frozen `e5003e8` defaults."
    yield "Previous uses the starting defaults. Candidate is the earlier experimental build run alongside Previous and pi. Every comparison requires all four builds on the same task, model and repetition. [Terminal-Bench stopped early](terminal.md). The three completed tasks are a small, nonrandom subset. The other graded attempts remain in the ledger. The release rerun generally came later, so provider and load changes can affect the comparisons."
    yield ""
    yield "## Outcomes"
    yield ""
    yield "Costs include both systems. Dollars and wall seconds are per attempt. Passes per dollar divides all passes by all spend in that row. A timeout stays in the denominator."
    yield ""
    head = ["Workload", "Model", "Harness", "Passed", "Passes/$", "Mean $", "Mean s", "Median s"]
    yield from table(head, ([*k, *score(r)] for k, r in cells(data)))
    yield "## Paired differences"
    yield ""
    yield f"Callosum minus each comparator. Success is in percentage points. Δ passes/$ is the change in successes per dollar. Cost and time use the percentage change in the mean. Brackets give 95% intervals over {DRAWS:,} paired task bootstrap samples, stratified by panel. Each draw keeps all repeats of an issue together. Intervals reflect only these tasks. Saturated pass rates can give zero-width intervals."
    yield ""
    yield from table(
        ["Workload", "Model", "Compared with", "Success (pp)", "Δ passes/$", "Cost (%)", "Wall (%)"], deltas(data)
    )
    yield "## Model traffic"
    yield ""
    yield "Means per trial. Requests count physical attempts, including retries. Questions count every typed decision sent, including repeated batches. Input tokens include cache reads and writes."
    yield ""
    yield from table(
        [
            "Workload",
            "Model",
            "Harness",
            "S1 requests",
            "Questions",
            "S2 requests",
            "S1 in",
            "S1 out",
            "S2 in",
            "S2 out",
            "Cache read",
            "Cache write",
        ],
        (
            [
                *k,
                *(avg(r, col, 1) for col in ("s1_requests", "s1_questions", "s2_requests")),
                *(
                    avg(r, col, 0)
                    for col in ("s1_input", "s1_output", "s2_input", "s2_output", "cache_read", "cache_write")
                ),
            ]
            for k, r in cells(data)
        ),
    )
    yield "## Totals including unsuccessful attempts"
    yield ""
    yield "The time column sums agent wall seconds across all attempts, including concurrent ones. USD covers all observed inference. pi uses only the generator. S2 in/req and out/req divide token totals by physical generator requests including retries."
    yield ""
    yield from table(
        [
            "Workload",
            "Model",
            "Harness",
            "USD",
            "Seconds",
            "S1 requests",
            "S2 requests",
            "S1 input",
            "S1 output",
            "S2 input",
            "S2 output",
            "S2 in/req",
            "S2 out/req",
        ],
        (
            [
                *k,
                f"{total(r, 'usd'):.5f}",
                f"{total(r, 'seconds'):,.1f}",
                *(
                    f"{total(r, col):,.0f}"
                    for col in ("s1_requests", "s2_requests", "s1_input", "s1_output", "s2_input", "s2_output")
                ),
                *(ratio(total(r, c), total(r, "s2_requests"), 0) for c in ("s2_input", "s2_output")),
            ]
            for k, r in cells(data)
        ),
    )
    warm = [t for t in data if t.pi_cache_warm]
    if warm:
        yield f"pi explicitly logged {int(total(warm, 'pi_cache_warm'))} cache warming requests across {len(warm)} attempts. Their usage and cost are included in the generator totals. The local fixture runner does not record these annotations."
        yield ""
    yield "## Cost sensitivity"
    yield ""
    yield "USD per attempt. The last two columns hold generator prices fixed or restore the historical Drex input rate. Both alternatives retain actual token volumes."
    yield ""
    yield from table(
        ["Workload", "Model", "Harness", "S1", "S2", "Total", "Fixed S2 rates", "Old S1 rate"],
        (
            [*k, *(avg(r, col, 5) for col in ("s1_usd", "s2_usd", "usd", "fixed_usd", "legacy_usd"))]
            for k, r in cells(data)
        ),
    )
    yield "## Runtime and reliability"
    yield ""
    yield "The first two numeric columns measure mean active seconds at the gateway. Overlapping requests to the same system count once. Both systems can run at once. All other columns are totals. A failed HTTP attempt can be retried successfully. An unanswered decision can fall back to local rules."
    yield ""
    yield from table(
        [
            "Workload",
            "Model",
            "Harness",
            "S1 s",
            "S2 s",
            "Walks",
            "HTTP errors",
            "429s",
            "Failed S1 asks",
            "Timeouts",
            "Recovered usage",
            "Missing usage",
        ],
        (
            [
                *k,
                avg(r, "s1_active_s"),
                avg(r, "s2_active_s"),
                *(
                    int(total(r, c))
                    for c in ("walks", "http_errors", "rate_limited", "s1_failures", "timeout", "recovered", "missing")
                ),
            ]
            for k, r in cells(data)
        ),
    )
    yield "## Who gathered evidence and checked the work"
    yield ""
    yield "Callosum event counts and seconds per attempt. First S2 measures time from the first user event to the first generation request, where recorded. Move sums decision latency. Watch sums decisions about running processes. Search sums search event durations, including local work. These can overlap other activity. Reads count evidence events, each of which can contain multiple files. Checks are tool executions chosen by the controller. Receipts are summaries rendered from the observed results. pi has no equivalent events."
    yield ""
    yield from table(
        [
            "Workload",
            "Model",
            "Harness",
            "First S2 s",
            "Move s",
            "Watch s",
            "Search s",
            "Confident searches",
            "Uncertain searches",
            "S1 reads",
            "S2 reads",
            "S1 checks",
            "Receipts",
        ],
        (
            [
                *k,
                avg(started, "first_generation_s") if started else "—",
                *(
                    avg(r, col)
                    for col in (
                        "move_s",
                        "watch_s",
                        "search_s",
                        "confident",
                        "uncertain",
                        "s1_reads",
                        "s2_reads",
                        "s1_checks",
                        "receipts",
                    )
                ),
            ]
            for k, r in cells(data)
            if r[0].arm != "pi"
            for started in [[t for t in r if t.first_generation_s is not None]]
        ),
    )
    yield "## Messages during work and hung commands"
    yield ""
    yield "Median seconds among successful trials with a timing. Status measures time from the message to the next agent reply. Steer measures time from correction to a command being stopped or the next generation starting. Hang and add_info measure wall time to completion."
    yield ""
    yield from table(["Task", "Model", "Harness", "Passed", "Timed", "Median s"], interactions(data))
    yield "## Terminal-Bench partial credit"
    yield ""
    yield "The fraction is averaged by attempt, so an instance with more tests has the same weight. Trials with no verifier fraction are absent from that average and remain in the pass count."
    yield ""
    tb = [r for r in data if r.panel.startswith("tb-")]
    profiles = {"All": ("tb-fast", "tb-ext"), "Repeated": ("tb-fast",), "Single": ("tb-ext",)}
    yield from table(
        ["Tasks", "Model", "Harness", "Passed", "With fraction", "Mean fraction"],
        (
            [*k, score(r)[0], len(f), f"{mean(f):.3f}" if f else "—"]
            for k, r in cells(tb, profiles)
            for f in [[t.tests_fraction for t in r if t.tests_fraction is not None]]
        ),
    )
    yield "## Original panel splits"
    yield ""
    splits = {PANELS[p]["title"]: (p,) for panels in SUITES.values() if len(panels) > 1 for p in panels}
    yield from table(head, ([*k, *score(r)] for k, r in cells(data, splits)))
    yield from additional(data, table, LABEL, paired)
    if measured_versions:
        yield from versions(measured_versions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed report differs")
    args = parser.parse_args()
    target = HERE / "measurements.md"
    data = measured()
    rendered = "\n".join(report(data))
    if args.check:
        if target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Stale measurements. Run python benchmarks/report.py")
    else:
        target.write_text(rendered, encoding="utf-8")
    print(f"{len(data):,} attempts in {len(PANELS)} panels")


if __name__ == "__main__":
    main()
