"""What did the controller do after rejecting a moderately confident stop?"""

import csv
import math
from itertools import pairwise
from typing import NamedTuple

from accounting import Request
from report import table
from verified import test_path

DEFAULTS = {"light": "current", "finish": "revised"}


class Continuation(NamedTuple):
    probability: float
    seconds: float
    starts: int
    later: int
    edits: int


COLUMNS = ["panel", "task", "model", "arm", "rep", *Continuation._fields]


def continuation(events, submitted):
    """Measure only once per attempt. A move proposal alone need not reach the confidence check."""
    paths = {p.removeprefix("./") for p in submitted if not test_path(p)}
    probability = elapsed = 0.0
    threshold_time = None
    starts = later = edits = 0
    pending = set()
    for event in events:
        kind = event["type"]
        if kind == "s2_start":
            starts += 1
        if threshold_time is None:
            if kind == "decision" and event["name"] == "sure":
                p = event.get("probabilities", {})
                if p.get("bar") == 0.9 and 0.5 <= p.get("done", 0) < 0.9:
                    probability = p["done"]
                    threshold_time = event["t"]
            continue
        elapsed = max(elapsed, event["t"] - threshold_time)
        if kind == "s2_start":
            later += 1
        if kind == "tool_start" and event["name"] in ("edit", "write") and not event.get("held"):
            pending.add(event["id"])
        if kind == "tool_done" and event["id"] in pending:
            pending.remove(event["id"])
            if event["ok"] and (change := event.get("change")) and change["path"].removeprefix("./") in paths:
                edits += 1
    return Continuation(probability, round(elapsed, 3), starts, later, edits)


def load(trials, path):
    expected = {t.key: t for t in trials if t.panel in DEFAULTS}
    records = {}
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected stopping columns")
        for panel, task, model, arm, rep, p, seconds, starts, later, edits in reader:
            key = (panel, task, model, arm, int(rep))
            if key not in expected:
                raise ValueError(f"Unexpected stopping record {key}")
            trial = expected.pop(key)
            r = Continuation(float(p), float(seconds), int(starts), int(later), int(edits))
            if (
                not all(map(math.isfinite, r))
                or min(r) < 0
                or not (r.probability == 0 or 0.5 <= r.probability < 0.9)
                or (not r.probability and (r.seconds or r.later or r.edits))
                or (arm != DEFAULTS[panel] and r.probability)
                or r.seconds > trial.seconds + 0.01
                or r.later > r.starts
            ):
                raise ValueError(f"Inconsistent stopping counts {key}")
            records[key] = r
    if expected:
        raise ValueError(f"Missing stopping record {min(expected)}")
    return records


class LaterCost(NamedTuple):
    generator: float
    decision_min: float
    decision_max: float


def later_cost(record: Continuation, requests: list[Request]) -> LaterCost:
    """Bound spend on calls started after the rejection, using generation order as a common clock."""
    generations = [r for r in requests if r.route != "drex"]
    if len(generations) != record.starts or any(r.status != 200 for r in generations):
        raise ValueError("Expected one successful request per generation start")
    if any(a.start_us + a.duration_us > b.start_us for a, b in pairwise(generations)):
        raise ValueError("Overlapping generations make the order ambiguous")
    if not record.probability:
        return LaterCost(0, 0, 0)
    boundary = record.starts - record.later
    # The previous generation had already started. The following one had not.
    # Keep a request tied at microsecond precision on the uncertain side.
    before = generations[boundary - 1].start_us if boundary else -1
    after = generations[boundary].start_us if record.later else math.inf
    decisions = [r for r in requests if r.route == "drex"]
    return LaterCost(
        math.fsum(r.usd for r in generations[boundary:]),
        math.fsum(r.usd for r in decisions if r.start_us > after),
        math.fsum(r.usd for r in decisions if r.start_us >= before),
    )


def spend(trials, alternative, records, requests):
    bills = {t.key: later_cost(records[t.key], requests[t.key]) for t in (*trials, *alternative)}
    later = [bills[t.key] for t in trials]
    generator = math.fsum(b.generator for b in later)
    lower = generator + math.fsum(b.decision_min for b in later)
    upper = generator + math.fsum(b.decision_max for b in later)
    default = math.fsum(t.usd for t in trials)
    other = math.fsum(t.usd for t in alternative)
    early = {(t.task, t.rep): t.passed for t in alternative}
    changed = [t for t in trials if t.passed != early[t.task, t.rep]]
    wins = sum(t.passed for t in changed)
    yield (
        f"Total model spend was ${default:.5f} at 0.90 and ${other:.5f} at 0.50. "
        f"At 0.90, generations started after the first rejected stop cost ${generator:.5f}. "
        f"Including Drex, the [request order](stopping.md#spending-after-a-rejected-stop) "
        f"places that spend between ${lower:.5f} and ${upper:.5f}. "
        "The lower setting can still require a final answer or more work."
    )
    yield ""
    yield (
        f"Matched by issue and repetition, {wins} passed only at 0.90 and {len(changed) - wins} only at 0.50. "
        f"Of the {len(changed)} pairs with different outcomes, "
        f"{sum(bool(records[t.key].probability) for t in changed)} recorded a rejected stop at 0.90."
    )
    yield ""


def describe(ordered, records, requests=None):
    (_, trials), (_, alternative) = ordered
    data = [(t, records[t.key]) for t in trials]
    default_starts = sum(r.starts for _, r in data)
    other_starts = sum(records[t.key].starts for t in alternative)
    difference = default_starts - other_starts
    later = sum(r.later for _, r in data)
    seconds = sum(t.seconds for t in trials) - sum(t.seconds for t in alternative)
    elapsed = sum(r.seconds for _, r in data)
    yield (
        f"We observed {default_starts} generation starts at 0.90 and {other_starts} at 0.50 "
        f"({difference:+d}). Total wall time differed by {seconds:+.1f} seconds. "
        f"At 0.90, the work after the first rejection totaled {later} starts and {elapsed:.1f} seconds. "
        "The two settings use fresh model calls. Earlier steps can diverge too."
    )
    yield ""
    if requests is not None:
        yield from spend(trials, alternative, records, requests)
    yield "On the 0.90 setting, how much work followed the first [rejected stop](stopping.md)?"
    yield "These are [trace totals](stopping.csv). Starts count generations launched by the controller."
    yield "The meter counts HTTP attempts, including retries. Later columns start at the first rejection."
    yield "Edits count attempts with a later successful direct edit or write to a submitted file outside"
    yield "recognized test paths. This can include scratch files and miss changes made in a shell."
    yield "The grade is for the final patch. Time after rejection includes tests and other tools."
    yield ""
    summary = []
    for hit in (True, False):
        group = [(t, r) for t, r in data if bool(r.probability) == hit]
        if group:
            summary.append(
                [
                    "Yes" if hit else "No",
                    f"{sum(t.passed for t, _ in group)}/{len(group)}",
                    sum(r.starts for _, r in group),
                    sum(r.later for _, r in group) if hit else "—",
                    f"{sum(r.seconds for _, r in group):.1f}" if hit else "—",
                    sum(bool(r.edits) for _, r in group) if hit else "—",
                ]
            )
    yield from table(["Rejected", "Pass", "Starts", "Later starts", "Later s", "Later edits"], summary)
