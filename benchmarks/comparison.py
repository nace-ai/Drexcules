"""Show how individual tasks contribute to the README results."""

import argparse
from collections import Counter
from dataclasses import dataclass
from statistics import mean, median

from report import LEDGER_LABEL, SUITES, avg, by_model, paired, ratio, table, total
from results import COMPARATORS, HERE, Trial, group, headline, measured


@dataclass(frozen=True)
class Task:
    name: str
    drexon: list[Trial]
    pi: list[Trial]

    @property
    def delta(self):
        return sum(t.passed for t in self.drexon) - sum(t.passed for t in self.pi)

    def cells(self):
        yield f"`{self.name}`"
        for attempts in (self.drexon, self.pi):
            yield f"{sum(t.passed for t in attempts)}/{len(attempts)}"
        yield f"{self.delta:+d}" if self.delta else "0"
        for key, decimals in (("usd", 5), ("seconds", 1)):
            yield " / ".join(avg(attempts, key, decimals) for attempts in (self.drexon, self.pi))


def tasks(rows):
    for (_, name), part in group(rows, "panel", "task").items():
        agents = group(part, "arm")
        yield Task(name, *(agents[arm,] for arm in COMPARATORS))


def contributions(rows):
    """Count distinct tasks and the number of additional passes on each side."""
    counts = Counter(item.delta for item in tasks(rows))
    return [
        sum(n for diff, n in counts.items() if diff > 0),
        counts[0],
        sum(n for diff, n in counts.items() if diff < 0),
        sum(diff * n for diff, n in counts.items() if diff > 0),
        sum(-diff * n for diff, n in counts.items() if diff < 0),
    ]


def leave_one_out(rows):
    """Remove all repetitions of exactly one matched task each time. Preserve the other weights."""
    cases = list(tasks(rows))
    if len(cases) < 2:
        return []

    def values(trials):
        successes = sum(t.passed for t in trials)
        cost = total(trials, "usd")
        return (
            100 * successes / len(trials),
            successes / cost if cost else None,
            cost / len(trials),
            mean(t.seconds for t in trials),
        )

    ranges = []
    for omitted in cases:
        first = values([r for item in cases if item is not omitted for r in item.drexon])
        second = values([r for item in cases if item is not omitted for r in item.pi])
        ranges.append([x - y if x is not None and y is not None else None for x, y in zip(first, second, strict=True)])
    return [
        "—" if None in column else f"{min(column):+.{digits}f} to {max(column):+.{digits}f}"
        for column, digits in zip(zip(*ranges, strict=True), (1, 2, 5, 1), strict=True)
    ]


def equal_weight(rows):
    """The same weight for every task, even if it has more attempts than its peers."""
    sets = list(group(rows, "panel", "task").values())
    rates = [mean(t.passed for t in trials) for trials in sets]
    cost = mean(mean(t.usd for t in trials) for trials in sets)
    seconds = mean(mean(t.seconds for t in trials) for trials in sets)
    return [
        rates.count(1),
        sum(0 < rate < 1 for rate in rates),
        rates.count(0),
        f"{mean(rates):.1%}",
        ratio(mean(rates), cost, 2),
        f"{cost:.5f}",
        f"{seconds:.1f}",
    ]


def tails(rows):
    """Per-attempt distribution. Count waiting and spending even when the task failed."""
    times = sorted(t.seconds for t in rows)
    return [
        len(times),
        f"{median(times):.1f}",
        f"{times[(9 * len(times) - 1) // 10]:.1f}",
        f"{times[-1]:.1f}",
        sum(t.timeout for t in rows),
        f"{total([t for t in rows if not t.passed], 'usd'):.5f}",
    ]


def traffic(drexon, pi):
    """Count the physical requests needed for each workload, including retries."""

    def both(*fields):
        return " / ".join(f"{sum(getattr(t, col) for t in trials for col in fields):,}" for trials in [drexon, pi])

    requests = sum(r.s1_requests for r in drexon)
    yield f"{requests:,}"
    yield ratio(total(drexon, "s1_questions"), requests, 2)
    yield ratio(100 * total(drexon, "s1_usd"), total(drexon, "usd"))
    yield both("s2_requests")
    yield both("s1_requests", "s2_requests")
    yield both("s1_input", "s2_input")
    yield both("s1_output", "s2_output")


def render(data):
    pairs = headline(data)
    groups = list(by_model(pairs, SUITES))
    yield "# DREXON and pi by task"
    yield ""
    yield f"The [README](../README.md#results) compares {len(pairs) // 2:,} attempts per agent. Each pair shares"
    yield "a task, generator, initial effort and repetition number. The models can sample different outputs."
    yield "Most attempts ran at different times. [Starting agents together](synchronized.md) checks how"
    yield "sensitive the local results are to timing. [Method and prices](README.md#measurement)."
    yield ""
    yield "## Where did the pass counts differ?"
    yield ""
    yield "The first three counts give the number of distinct tasks on which DREXON passed more often,"
    yield "equally often or less often than pi. A tie can include failures. The last two columns add up"
    yield "the extra passes on each side. Subtract the last column from the preceding one to recover"
    yield "the difference in the README. A task with four attempts can contribute up to four extra passes."
    yield ""
    yield from table(
        ["Workload", "Model", "More", "Same", "Fewer", "Extra passes for DREXON", "Extra passes for pi"],
        ([title, model, *contributions(part)] for title, model, part in groups),
    )
    yield "## Paired differences"
    yield ""
    yield "Pass rate and passes per dollar use DREXON minus pi. Cost and time show percentage changes"
    yield "relative to pi. Negative cost or time means less expenditure or waiting with DREXON."
    yield "Brackets show 95% intervals from 5,000 paired bootstrap draws over tasks, keeping repetitions"
    yield "together and sampling separately within each panel. A row of all passes gives a zero-width"
    yield "interval for the pass difference. This cannot establish equal performance on future tasks."
    yield "The original 36 Verified issues have two or four attempts each. The additional 24 have one."
    yield ""
    drexon, pi = COMPARATORS
    yield from table(
        ["Workload", "Model", "Pass (points)", "Passes/USD", "Cost (%)", "Time (%)"],
        ([title, model, *paired(part, pi, reference=drexon)] for title, model, part in groups),
    )
    yield "## How much did the attempts cost?"
    yield ""
    yield "Dollar totals include unsuccessful attempts. DREXON uses both models. pi uses the generator."
    yield "For each agent we also sum wall time across all attempts, including overlapping ones."
    yield "The elapsed time of the whole evaluation varies with concurrency."
    yield ""

    def by_agent():
        for title, model, part in groups:
            arms = group(part, "arm")
            yield title, model, arms[drexon,], arms[pi,]

    def totals():
        for title, model, a, b in by_agent():
            yield [
                title,
                model,
                f"{total(a, 's1_usd'):.5f}",
                f"{total(a, 's2_usd'):.5f}",
                f"{total(a, 'usd'):.5f}",
                f"{total(b, 'usd'):.5f}",
                f"{total(a, 'seconds'):,.1f} / {total(b, 'seconds'):,.1f}",
            ]

    yield from table(
        ["Workload", "Model", "S1 USD", "S2 USD", "DREXON USD", "pi USD", "Seconds (DREXON / pi)"],
        totals(),
    )

    def per_agent():
        for title, model, a, b in by_agent():
            yield title, model, LEDGER_LABEL[drexon], a
            yield title, model, LEDGER_LABEL[pi], b

    yield "## How consistent were repeated attempts?"
    yield ""
    yield "All, Some and None count tasks by how many of their attempts passed. Only repeated panels"
    yield "appear here. Each task contributes its own pass rate, mean cost and mean time with equal"
    yield "weight. Passes per dollar divides the average pass rate by the average cost. The README counts"
    yield "every attempt equally, which gives twice the weight to the 12 original Verified issues with"
    yield "four attempts as to the 24 with two. This table gives each of the 36 issues the same weight."
    yield ""
    yield from table(
        ["Workload", "Model", "Agent", "All", "Some", "None", "Pass rate", "Passes/USD", "Mean USD", "Mean s"],
        (
            [title, model, agent, *equal_weight(rows)]
            for title, model, agent, rows in per_agent()
            if all(len(trials) > 1 for trials in group(rows, "panel", "task").values())
        ),
    )
    yield "## How long did the slowest attempts take?"
    yield ""
    yield "These times include failures and timeouts. P90 is the shortest time covering at least 90% of"
    yield "the observed attempts, rounded for display. On small samples this may be the maximum."
    yield "Failed USD sums spending on all unsuccessful attempts, already included in the cost totals."
    yield ""
    yield from table(
        ["Workload", "Model", "Agent", "Attempts", "Median s", "P90 s", "Max s", "Timeouts", "Failed USD"],
        ([title, model, agent, *tails(rows)] for title, model, agent, rows in per_agent()),
    )
    yield "## Could a single task change the conclusion?"
    yield ""
    yield "We checked the influence of long runs after seeing the reserved issues. For **each** task,"
    yield "omit that task and all its repetitions from both agents, then recompute each difference."
    yield "Each range covers the smallest and largest observed difference, DREXON minus pi. Cost"
    yield "and time use means per attempt. Different endpoints can come from different omissions."
    yield "Crossing zero means a single task can change which agent leads. These are sensitivity"
    yield "ranges, distinct from the bootstrap intervals above. All attempts count in the README."
    yield ""
    yield from table(
        ["Workload", "Model", "Pass (points)", "Passes/USD", "USD", "Seconds"],
        ([title, model, *limits] for title, model, part in groups if (limits := leave_one_out(part))),
    )
    yield "## How much work went through each model?"
    yield ""
    yield "System 1 can send multiple questions in one call. Questions per call and share of total cost"
    yield "are calculated over the full DREXON workload. Paired totals give **DREXON / pi**."
    yield "All calls and token totals include both systems, failed attempts and retries. Input includes"
    yield "cache reads and writes. Tokenizers and prices differ, so a token count alone cannot predict cost."
    yield ""
    yield from table(
        [
            "Workload",
            "Model",
            "S1 calls",
            "Questions per S1 call",
            "S1 cost (%)",
            "Generator calls",
            "All calls",
            "Input tokens",
            "Output tokens",
        ],
        ([title, model, *traffic(a, b)] for title, model, a, b in by_agent()),
    )

    yield "## Individual tasks"
    yield ""
    yield "Within a table, tasks with fewer DREXON passes appear first. The last two columns give"
    yield "means per attempt in the order **DREXON / pi**, including all failures and retries."
    yield "For request counts, cache reads and tokens on each attempt, [open the offline viewer](README.md#explore-individual-tasks)."
    yield ""
    for title, model, part in groups:
        yield f"### {title} · {model}"
        yield ""
        ordered = sorted(tasks(part), key=lambda t: (t.delta, t.name))
        yield from table(
            ["Task", "DREXON", "pi", "Pass difference", "USD", "Seconds"],
            (list(t.cells()) for t in ordered),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    doc = "\n".join(render(measured()))
    path = HERE / "comparison.md"
    if options.check:
        if doc != path.read_text(encoding="utf-8"):
            raise SystemExit("Stale task comparisons. Run python benchmarks/comparison.py")
    else:
        path.write_text(doc, encoding="utf-8")


if __name__ == "__main__":
    main()
