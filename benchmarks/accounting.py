"""Reconcile primary and follow-up attempts with individual gateway requests, including retries and cancelled calls."""

import argparse
import csv
import gzip
import itertools
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, fields
from pathlib import Path
from statistics import fmean

from report import LEDGER_LABEL, SUITES, by_model, score, table
from results import ALL_ARMS, ARMS, COMPARATORS, DREX, FOLLOWUP, HERE, Trial, comparable, group, measured, measured_keys
from usage import Receipt


@dataclass(frozen=True, slots=True)
class Request:
    # 1-based index into the specified plan order. No provider IDs or absolute timestamps.
    attempt: int
    number: int
    body: int  # First request with this body, within this attempt only.
    start_us: int  # Relative to first request.
    duration_us: int
    status: int  # HTTP status, 0 for no response.
    route: str  # drex, sonnet, ds
    backend: str  # Resolved Drex model or generator provider from the response.
    effort: str
    questions: int
    input: int  # Inclusive of both cache categories.
    output: int
    cache_read: int
    cache_write: int
    reported_usd: float  # Zero for the rate card or a confirmed unbilled DeepSeek response.
    recovered: int

    @property
    def zero_charge(self):
        return self.route == "ds" and self.input > 0 and self.reported_usd == 0

    @property
    def usd(self):
        if self.route == "drex":
            return self.input * DREX / 1e6
        if self.route == "ds" or self.reported_usd:
            return self.reported_usd
        fresh = self.input - self.cache_read - self.cache_write
        return (2 * fresh + 0.1 * self.cache_read + 2.5 * self.cache_write + 10 * self.output) / 1e6

    def validate(self):
        if min(self.number, self.attempt, self.body) < 1 or self.body > self.number:
            raise ValueError("Invalid request identity")
        if self.route not in {"drex", "ds", "sonnet"} or self.effort not in {"", "low", "medium", "high"}:
            raise ValueError("Unexpected model route or reasoning effort")
        if self.status != 0 and not 100 <= self.status < 600:
            raise ValueError("Invalid HTTP status")
        if not re.fullmatch(r"[A-Za-z0-9 ._-]{0,50}", self.backend):
            raise ValueError("Invalid backend name")
        if (
            min(
                self.start_us,
                self.duration_us,
                self.input - self.cache_read - self.cache_write,
                self.output,
                self.questions,
                self.cache_read,
                self.cache_write,
                self.reported_usd,
            )
            < 0
        ):
            raise ValueError("Negative timing, token or cost field")
        if not math.isfinite(self.reported_usd) or self.recovered not in (0, 1):
            raise ValueError("Invalid usage receipt")
        if self.route == "drex":
            if not self.questions or self.effort or self.cache_read or self.cache_write or self.reported_usd:
                raise ValueError("Invalid Drex usage")
        elif self.questions or (self.route == "ds" and self.cache_write):
            raise ValueError("Invalid generator usage")
        if self.zero_charge and (self.status != 200 or not self.output):
            raise ValueError("Incomplete usage for a zero charge")


def active(rows):
    """Union of gateway intervals for one system, in seconds. A timed-out client may already have exited."""
    end = duration = 0
    for row in sorted(rows, key=lambda p: p.start_us):
        stop = row.start_us + row.duration_us
        duration += max(0, stop - max(row.start_us, end))
        end = max(end, stop)
    return duration / 1e6


def reconcile(trial: Trial, rows: list[Request]) -> None:
    if rows and (rows[0].start_us or any(a.start_us > b.start_us for a, b in itertools.pairwise(rows))):
        raise ValueError(f"Non-chronological requests for {trial.key}")
    for i, p in enumerate(rows, 1):
        p.validate()
        if (
            i != p.number
            or p.route not in ("drex", trial.model)
            or rows[p.body - 1].body != p.body
            or rows[p.body - 1].route != p.route
        ):
            raise ValueError(f"Unexpected request {i} for {trial.key}")
    s1 = [r for r in rows if r.route == "drex"]
    s2 = [r for r in rows if r.route != "drex"]
    values = {
        "s1_requests": len(s1),
        "s2_requests": len(s2),
        "s1_questions": sum(r.questions for r in s1),
        "cache_read": sum(r.cache_read for r in s2),
        "cache_write": sum(r.cache_write for r in s2),
        "http_errors": sum(r.status != 200 for r in rows),
        "rate_limited": sum(r.status == 429 for r in rows),
        "missing": sum(r.status == 200 and (not r.input or (r.route != "drex" and not r.output)) for r in rows),
        "recovered": sum(r.recovered for r in rows),
    }
    for name, requests in (("s1", s1), ("s2", s2)):
        values[name + "_input"] = sum(r.input for r in requests)
        values[name + "_output"] = sum(r.output for r in requests)
        if abs(active(requests) - getattr(trial, name + "_active_s")) > (len(requests) + 6) / 1e6:
            raise ValueError(f"Incorrect {name} active time on {trial.key}")
        if not math.isclose(math.fsum(r.usd for r in requests), getattr(trial, name + "_usd"), rel_tol=0, abs_tol=1e-9):
            raise ValueError(f"Incorrect {name} cost on {trial.key}")
    for name, value in values.items():
        if value != getattr(trial, name):
            raise ValueError(f"Incorrect {name} on {trial.key}")


def load(path: Path, trials: list[Trial], *, order=None):
    by = defaultdict(list)
    columns = fields(Request)
    with gzip.open(path, "rt", encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != [c.name for c in columns]:
            raise ValueError("Unknown request schema")
        for line in reader:
            r = Request(*(field.type(v) for field, v in zip(columns, line, strict=True)))
            by[r.attempt].append(r)
    indices = {key: i for i, key in enumerate(measured_keys() if order is None else order, 1)}
    result = {}
    for t in trials:
        rows = by.pop(indices[t.key], [])
        reconcile(t, rows)
        result[t.key] = rows
    if by:
        raise ValueError("Requests outside the measured attempts")
    return result


@dataclass(frozen=True, slots=True)
class Timing:
    gateway: float
    outside_min: float
    overrun: bool


def timing(trial, requests):
    """One clock for the two routes. A cancelled call can outlive the client."""
    seconds = active(requests)
    span = max((r.start_us + r.duration_us for r in requests), default=0) / 1e6
    return Timing(seconds, max(0.0, trial.seconds - seconds), span > trial.seconds + 0.01)


def wall_time(trials, data):
    primary = [t for t in trials if t.arm in COMPARATORS and t.panel not in FOLLOWUP["exclude"]]
    if not primary:
        return
    yield "## Time outside model calls"
    yield ""
    yield "S1 and S2 are mean seconds with a gateway request in flight for that system. The gateway"
    yield "column counts time with either system active, counting overlapping intervals just once."
    yield "It includes network time and queuing on the shared account. These client measurements"
    yield "cannot separate a provider’s execution time from the wait for a response."
    yield ""
    yield "For each attempt we subtract gateway time from wall time and clamp at zero. The last"
    yield "column averages that **lower bound** on time outside requests. It includes startup,"
    yield "local work, commands and retry delays. A test can run during generation, so some"
    yield "tool time also falls inside the gateway interval. These durations cannot predict"
    yield "what would happen if a model returned instantly."
    yield ""
    windows = {t.key: timing(t, data[t.key]) for t in trials}
    late = [t for t in trials if windows[t.key].overrun]
    if late:
        yield (
            f"In {len(late)} primary or follow-up attempts the span from the first request start "
            "to the last response or timeout exceeded the agent’s wall time by more than 10 ms. "
            "A request can continue after the agent stops waiting. We retain its full gateway "
            "duration and any reported usage. Other attempts can also have a late response."
        )
        yield ""
        yield from table(
            ["Panel", "Task", "Rep", "Model", "Agent", "Wall s", "Gateway s"],
            (
                [
                    t.panel,
                    t.task,
                    t.rep,
                    LEDGER_LABEL[t.model],
                    LEDGER_LABEL[t.arm],
                    f"{t.seconds:.2f}",
                    f"{windows[t.key].gateway:.2f}",
                ]
                for t in late
            ),
        )

    def mean(values):
        return f"{fmean(values):.2f}"

    def times():
        for title, model, rows in by_model(primary, SUITES):
            for agent in COMPARATORS:
                part = [t for t in rows if t.arm == agent]
                if not part:
                    continue

                yield [
                    title,
                    model,
                    LEDGER_LABEL[agent],
                    len(part),
                    *(mean(getattr(t, k) for t in part) for k in ("seconds", "s1_active_s", "s2_active_s")),
                    mean(windows[t.key].gateway for t in part),
                    mean(windows[t.key].outside_min for t in part),
                ]

    yield from table(
        ["Workload", "Model", "Agent", "Attempts", "Wall s", "S1 s", "S2 s", "Gateway s", "Min outside s"], times()
    )


def rate_effects(trials, reference="current"):
    """Show both the full comparison and the selected pairs that never saw a 429."""
    for title, model, trials_for_model in by_model(trials, SUITES):
        if not any(t.arm == reference for t in trials_for_model):
            continue
        for other in ARMS[1:]:
            names = (reference, other)
            selected = [t for t in trials_for_model if t.arm in names]
            if not any(t.rate_limited for t in selected):
                continue
            pairs = group(selected, "panel", "task", "rep")
            if any(len(pair) != 2 or {t.arm for t in pair} != set(names) for pair in pairs.values()):
                raise ValueError(f"Unmatched rate limit observations in {title}")
            quiet = [p for p in pairs.values() if not any(t.rate_limited for t in p)]
            affected = {(t.panel, t.task) for t in selected if t.rate_limited}
            all_reps = [p for p in quiet if (p[0].panel, p[0].task) not in affected]
            for subset, groups in (
                ("All", list(pairs.values())),
                ("No 429 in pair", quiet),
                ("No 429 on task", all_reps),
            ):
                if subset == "No 429 on task" and all_reps == quiet:
                    continue
                row = [title, model, LEDGER_LABEL[other], subset, len({(p[0].panel, p[0].task) for p in groups})]
                results = []
                for arm in names:
                    attempts = [t for p in groups for t in p if t.arm == arm]
                    results.append(score(attempts)[:4] if attempts else ["—"] * 4)
                yield row + [f"{a} vs {b}" for a, b in zip(*results, strict=True)]


def verify_receipts(path: Path, data):
    requests = {(r.attempt, r.number): r for rows in data.values() for r in rows}
    checked = {}
    columns = fields(Receipt)
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != [c.name for c in columns]:
            raise ValueError("Unknown receipt schema")
        for row in reader:
            receipt = Receipt(*(field.type(v) for field, v in zip(columns, row, strict=True)))
            key = receipt.attempt, receipt.number
            if key not in requests or key in checked:
                raise ValueError(f"Unmatched or duplicate receipt {key}")
            receipt.verify(requests[key])
            checked[key] = receipt
    if any((r.recovered or r.zero_charge) and key not in checked for key, r in requests.items()):
        raise ValueError("Missing receipt for a recovered or zero-charge generation")
    return checked


def receipt_coverage(trials, data, receipts):
    """Coverage of observed generator charges by panel, counting only independent receipts."""
    for arm in COMPARATORS:
        selected = [t for t in trials if t.arm == arm and t.panel not in FOLLOWUP["exclude"]]
        for (model,), subset in group(selected, "model").items():
            panels = defaultdict(list)
            for t in subset:
                panels[t.panel].extend(r for r in data[t.key] if r.route == model and r.usd > 0)
            checked = []
            peaks = 0
            for requests in panels.values():
                if not requests:
                    continue
                maximum = max(p.usd for p in requests)
                matches = [p for p in requests if not p.recovered and (p.attempt, p.number) in receipts]
                checked.extend(matches)
                peaks += any(math.isclose(p.usd, maximum, rel_tol=0, abs_tol=1e-12) for p in matches)
            all_calls = [r for requests in panels.values() for r in requests]
            yield [
                LEDGER_LABEL[arm],
                LEDGER_LABEL[model],
                f"{len(checked):,}/{len(all_calls):,}",
                f"{math.fsum(r.usd for r in checked):.6f} / {math.fsum(r.usd for r in all_calls):.6f}",
                f"{peaks}/{len(panels)}",
            ]


def audit(trials, data, receipts=None):
    rows = [item for t in trials for item in data[t.key]]
    yield "# Model request audit"
    yield ""
    yield f"The [request ledger](requests.csv.gz) contains {len(rows):,} gateway POSTs across {len(trials):,} primary and follow-up attempts. Recomputing the token counts, model costs, request counts, error counts and active times from these rows matches [trials.csv](trials.csv) and [followup.csv](followup.csv) within rounding. Attempts retain failed calls. No trial relies on a final agent cost summary."
    yield ""
    yield "Frozen is `e5003e8`. Drexon is the later build used for the README outside Terminal-Bench. Both use the same baseline and pi controls."
    yield ""
    yield "## Generator routing"
    yield ""
    yield "Effort records the request that reached the gateway. For Sonnet, pi uses a [per-message setting](https://platform.claude.com/docs/en/build-with-claude/effort-per-message). Its last system message sets the active effort over a top-level `low`. We record the last override. Drexon sets the request-level field. These observations cannot confirm what an upstream provider ultimately executed."
    yield ""
    yield "All agents start with the same configured effort per model. Drexon can lower it after a reasoning-only reply exhausts the output allowance. OpenRouter selects the upstream provider. The table uses physical requests, so a long run can contribute many observations. A different provider mix or cache hit rate can affect both cost and speed."
    yield ""

    def routing():
        for route, effort in (("ds", "high"), ("sonnet", "medium")):
            for arm in ALL_ARMS:
                subset = [r for t in trials if t.arm == arm for r in data[t.key] if r.route == route]
                if not subset:
                    continue
                providers = Counter(p.backend or "unknown" for p in subset)
                levels = Counter(p.effort or "unspecified" for p in subset if p.effort != effort)
                summary = ", ".join(f"{n:,} {k}" for k, n in levels.most_common()) or "0"
                top = providers.most_common(3)
                yield [
                    LEDGER_LABEL[route],
                    LEDGER_LABEL[arm],
                    len(subset),
                    effort,
                    summary,
                    ", ".join(f"{k} ({n:,})" for k, n in top),
                    len(subset) - sum(n for _, n in top),
                ]

    yield from table(
        ["Model", "Agent", "POSTs", "Configured", "Other effort", "Most frequent providers", "Rest"], routing()
    )
    if receipts:
        yield "## Provider receipts"
        yield ""
        yield "We compared a [sample of provider receipts](receipts.csv) with the ledger. Input, output and cached read counts match exactly. The charge matches within 0.0000000011 USD per request. For Sonnet, this checks the cache-aware rate card against upstream inference cost. DeepSeek uses the reported total charge. Calls recovered from receipts are counted separately because their stream data was incomplete."
        yield ""

        def checked():
            for route in ("sonnet", "ds"):
                matched = [p for p in rows if p.route == route and (p.attempt, p.number) in receipts]
                independent = [p for p in matched if not p.recovered]
                yield [
                    LEDGER_LABEL[route],
                    len(independent),
                    len(matched) - len(independent),
                    f"{math.fsum(p.usd for p in independent):.6f}",
                ]

        yield from table(["Route", "Cross-checked calls", "Recovered calls", "Cross-checked USD"], checked())
        yield "The sample covers available generation IDs during periodic checks. It is a spot check. It cannot establish the billed amount of calls for which the gateway saw no response."
        yield ""
        unbilled = [(t, p) for t in trials for p in data[t.key] if p.zero_charge]
        if unbilled:
            yield "The following DeepSeek calls reported tokens and an explicit zero charge. Each has a"
            yield "matching receipt. We retain the requests, tokens, elapsed time and original grades."
            yield "The fixed-rate sensitivity analysis prices these tokens at the same rates as other calls."
            yield ""
            yield from table(
                ["Panel", "Task", "Agent", "Rep", "Request", "Input", "Output", "Passed"],
                (
                    [t.panel, f"`{t.task}`", LEDGER_LABEL[t.arm], t.rep, p.number, p.input, p.output, t.passed]
                    for t, p in unbilled
                ),
            )
        if any(t.arm == FOLLOWUP["arm"] for t in trials):
            yield "For the two agents in the README we also checked large charges. Each cell below covers"
            yield "generator calls with a positive observed cost. The first two ratios count independently"
            yield "verified calls and their cost against the totals. The last counts panels where at least"
            yield "one highest-cost call matched, using individual [panel IDs](plan.toml) before aggregation."
            yield "A receipt used to recover missing usage cannot independently verify that same charge."
            yield ""
            yield from table(
                ["Agent", "Generator", "Calls", "USD", "Panel maxima"],
                receipt_coverage(trials, data, receipts),
            )
    yield "## Usage and retries"
    yield ""
    calls = [p for p in rows if p.route == "drex"]
    resolved = Counter(r.backend or "unknown" for r in calls if r.status == 200)
    yield (
        f"The gateway submitted {sum(r.questions for r in calls):,} typed questions in {len(calls):,} System 1 requests. Successful responses reported "
        + ", ".join(f"`{k}` ({n:,})" for k, n in resolved.most_common())
        + "."
    )
    yield ""
    yield f"HTTP 429 appeared {sum(r.status == 429 for r in rows):,} times. Generation receipts restored usage on {sum(r.recovered for r in rows):,} interrupted calls. Errors without usage contribute zero **observed** tokens. If the gateway received no response, the actual bill can be higher even when a retry succeeded."
    yield ""
    unconfirmed = [(t, r) for t in trials for r in data[t.key] if not r.status]
    if unconfirmed:
        yield "The rows below received no HTTP response. For sensitivity, the last column estimates the extra cost **if** the unconfirmed call was billed like the first successful request with the same body. That estimate stays outside the primary totals."
        yield ""

        def gaps():
            for t, r in unconfirmed:
                twin = next((p for p in data[t.key] if p.body == r.body and p.status == 200), None)
                yield [
                    t.panel,
                    t.task,
                    t.rep,
                    LEDGER_LABEL[t.model],
                    LEDGER_LABEL[t.arm],
                    r.route,
                    f"{r.duration_us / 1e6:.1f}",
                    f"${twin.usd:.7f}" if twin else "unknown",
                ]

        yield from table(["Panel", "Task", "Rep", "Generator", "Agent", "Route", "Gateway s", "Possible USD"], gaps())
    if any(t.rate_limited for t in trials):
        yield "## Rate limits and matched latency"
        yield ""
        yield "For each agent we count attempts with at least one HTTP 429, then individual rate-limited requests by system. The gateway ledger includes all graded attempts, including unmatched Terminal-Bench work. The comparison below uses only matched tasks and keeps rate-limited attempts in the unfiltered rows. Overlapping requests and retry delays mean that subtracting time spent on 429 responses would give a misleading estimate."
        yield ""
        yield from table(
            ["Agent", "Affected attempts", "S1 429s", "S2 429s"],
            (
                [
                    LEDGER_LABEL[arm],
                    f"{sum(t.rate_limited > 0 for t in subset)}/{len(subset)}",
                    *(
                        sum(p.status == 429 and (p.route == "drex") == is_drex for t in subset for p in data[t.key])
                        for is_drex in (True, False)
                    ),
                ]
                for arm in ALL_ARMS
                if (subset := [t for t in trials if t.arm == arm])
            ),
        )
        yield "Read each cell as **Frozen vs the named comparator**. The first filter removes both attempts if either saw a 429 on that repetition. The stricter filter removes all repetitions of any affected task. We omit unchanged comparisons and identical filters. USD and seconds are means per attempt. The filters can select easier tasks or shorter runs, especially when one policy generates more requests. These subsets cannot tell us what would have happened without rate limits."
        yield ""
        yield from table(
            ["Workload", "Generator", "Against", "Selection", "Tasks", "Pass", "Pass/$", "USD", "Wall s"],
            rate_effects(comparable(trials)),
        )
        if any(t.arm == "revised" for t in trials):
            yield "The same filters below use **Drexon vs the named comparator**. The later build has no Terminal-Bench measurements."
            yield ""
            yield from table(
                ["Workload", "Generator", "Against", "Selection", "Tasks", "Pass", "Pass/$", "USD", "Wall s"],
                rate_effects(comparable(trials), reference="revised"),
            )
    yield from wall_time(trials, data)
    yield "## Reading the file"
    yield ""
    yield "`attempt` is the one-based position in `results.measured_keys()`, the primary positions followed by the follow-up positions in the ordered [plan](plan.toml). Within an attempt, `number` counts requests by start time. `body` identifies the first identical payload in that attempt. It does not distinguish a retry from an intentional repeat. Times are microseconds relative to the first gateway request. `status` 0 means no response. Active time counts overlapping intervals once per system and can extend beyond the client’s exit. It differs from task wall time."
    yield ""
    yield "Input includes cache reads and writes. `reported_usd` is the upstream charge when supplied. For Drex and for Sonnet with a zero field, use the [measurement rates](README.md#measurement). A DeepSeek response with tokens and a zero price requires an independent receipt. `recovered` marks a receipt obtained after a stream stopped. The ledger omits request and response text, payload hashes, credentials, provider IDs and absolute timestamps."
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    trials = measured()
    data = load(HERE / "requests.csv.gz", trials)
    receipts = verify_receipts(HERE / "receipts.csv", data)
    text = "\n".join(audit(trials, data, receipts))
    out = HERE / "routing.md"
    if args.check:
        if text != out.read_text(encoding="utf8"):
            raise SystemExit("Stale audit. Run python benchmarks/accounting.py")
    else:
        out.write_text(text, encoding="utf8")


if __name__ == "__main__":
    main()
