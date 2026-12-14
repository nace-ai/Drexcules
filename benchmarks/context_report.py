"""Pair compaction policies on the same observed Terminal-Bench tool results."""

import argparse
import csv
import math
from dataclasses import dataclass, fields
from statistics import median

from report import LEDGER_LABEL, table
from results import DREX, HERE, PLAN, read

POLICIES = ("current", "baseline")


@dataclass(frozen=True)
class Replay:
    origin: str
    task: str
    model: str
    rep: int
    policy: str
    tokens: int
    results: int
    at_limit: int
    chars: int
    considered: int
    judged: int
    unanswered: int
    removed: int
    saved: int
    asks: int
    failures: int
    requests: int
    limited: int
    http_errors: int
    input: int
    output: int
    seconds: float

    @property
    def key(self):
        return self.origin, self.task, self.model, self.rep

    def validate(self):
        if any(isinstance(n, (float, int)) and (n < 0 or not math.isfinite(n)) for n in vars(self).values()):
            raise ValueError(f"Invalid measurement {self.key}")
        if not (
            self.tokens >= 80_000
            and self.at_limit <= self.results
            and self.unanswered <= self.judged <= self.considered <= self.results
            and self.removed <= self.considered
            and self.saved <= self.chars <= self.results * 4000
            and bool(self.saved) == bool(self.removed)
            and self.limited <= self.http_errors <= self.requests
            and self.failures <= self.asks <= self.requests
            and self.asks == math.ceil(self.judged / 8)
        ):
            raise ValueError(f"Inconsistent replay {self.key}")
        if self.policy == "current" and self.asks > 4:
            raise ValueError(f"Too many batches {self.key}")
        if self.policy == "baseline" and self.judged != self.considered:
            raise ValueError(f"Missing question {self.key}")


def replayed(trials):
    """The one replay batch finished before the cutoff. Do not infer any later traces."""
    selected = PLAN["terminal_cutoff"]["replays"]
    return [r for r in trials if r.panel.startswith("tb-") and r.task in selected.get(r.arm, ())]


def matched(rows, trials):
    eligible = {
        (r.arm, r.task, r.model, r.rep) for r in trials if r.panel.startswith("tb-") and r.arm != "pi" and r.compactions
    }
    pairs = {}
    for row in rows:
        row.validate()
        pair = pairs.setdefault(row.key, {})
        if row.policy not in POLICIES or row.policy in pair:
            raise ValueError(f"Unknown or repeated policy for {row.key}")
        pair[row.policy] = row
    if not eligible or set(pairs) != eligible:
        raise ValueError("Replays must cover exactly the Terminal-Bench traces with compaction")
    for key, pair in pairs.items():
        if len(pair) != 2 or len({(r.tokens, r.results, r.at_limit, r.chars) for r in pair.values()}) != 1:
            raise ValueError(f"Unmatched input for {key}")
    return pairs


def load(path):
    with path.open(encoding="utf-8", newline="") as f:
        data = csv.DictReader(f)
        if data.fieldnames != [k.name for k in fields(Replay)]:
            raise ValueError("Unexpected replay columns")
        return [Replay(**{k.name: k.type(r[k.name]) for k in fields(Replay)}) for r in data]


def summary(pairs):
    for policy in POLICIES:
        rows = [p[policy] for p in pairs.values()]
        tokens = sum(r.input for r in rows)
        yield [
            LEDGER_LABEL[policy],
            *(
                f"{sum(getattr(r, attr) for r in rows):,}"
                for attr in (
                    "considered",
                    "judged",
                    "removed",
                    "saved",
                    "asks",
                    "requests",
                    "http_errors",
                    "failures",
                    "input",
                    "output",
                )
            ),
            f"${tokens * DREX / 1e6:.5f}",
            f"{median(r.seconds for r in rows):.3f}",
        ]


def report(pairs):
    yield "# Replaying the first context compaction"
    yield ""
    traces = [p["current"] for p in pairs.values()]
    count = len(traces)
    yield (
        f"We replayed {count} Terminal-Bench prefixes under the Frozen (`e5003e8`) and Previous policies. Each is the first compaction "
        "in a primary run of Previous or Candidate. These were the available traces when the replay batch ran. "
        "Later traces were never replayed because [collection stopped](terminal.md). "
        "The [cutoff list](plan.toml) names the sources. Both policies see the same events through that point. "
        "No commands or generator requests run in this replay."
    )
    yield ""
    yield (
        f"The event logs include {sum(t.chars for t in traces):,} characters in {sum(t.results for t in traces):,} "
        f"tool results from generator calls. {sum(t.at_limit for t in traces):,} reach the logging limit of 4,000 "
        "characters. Long outputs are tails. A duplicate in a replay can have a different unseen beginning. "
        "The live policy compares complete outputs. These measurements exclude reasoning and do not estimate "
        "the size or price of the next prompt."
    )
    yield ""
    yield from table(
        [
            "Policy",
            "Eligible",
            "Judged",
            "Shortened",
            "Chars saved",
            "Batches",
            "HTTP",
            "HTTP errors",
            "Failed batches",
            "S1 in",
            "S1 out",
            "USD",
            "Median s",
        ],
        summary(pairs),
    )
    yield (
        "Counts and costs are totals. Both policies protect the six most recent steps. "
        "The current policy removes older exact copies and judges up to 32 of the largest remaining "
        "outputs in at most four batches. Previous judges all eligible outputs. HTTP includes retries. "
        "Median wall time covers candidate selection, decisions and shortening per prefix."
    )
    yield ""
    yield from table(
        ["Source of trace", "Traces", "More characters saved by current", "Same", "Fewer"],
        (
            [LEDGER_LABEL[origin], len(delta), sum(d > 0 for d in delta), delta.count(0), sum(d < 0 for d in delta)]
            for origin in ("current", "candidate", "baseline")
            if (delta := [p["current"].saved - p["baseline"].saved for k, p in pairs.items() if k[0] == origin])
        ),
    )
    yield (
        "Small differences can reflect decision variability. The 147 historical event streams used in the "
        "earlier README were unavailable. This fresh comparison cannot reproduce its prompt reduction estimate. "
        "See [the data](context.csv), [replay instructions](reproduce.md#replay-a-compaction), "
        "and [live context changes](measurements.md#live-context-compaction-on-terminal-bench)."
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    body = "\n".join(report(matched(load(HERE / "context.csv"), replayed(read())))) + "\n"
    doc = HERE / "context.md"
    if args.check:
        if doc.read_text(encoding="utf-8") != body:
            raise SystemExit("Run python benchmarks/context_report.py to refresh context.md")
    else:
        doc.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()
