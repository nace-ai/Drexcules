"""Reconcile primary attempts with individual gateway requests, including retries and cancelled calls."""

import argparse
import csv
import gzip
import itertools
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, fields
from pathlib import Path

from report import LABEL, table
from results import ARMS, DREX, HERE, Trial, expected, read


@dataclass(frozen=True, slots=True)
class Request:
    # 1-based index into results.expected(). No provider IDs or absolute timestamps.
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
    reported_usd: float  # Zero if the rate card applies.
    recovered: int

    @property
    def usd(self):
        if self.route == "drex":
            return self.input * DREX / 1e6
        if self.reported_usd:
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
        elif self.questions or (self.route == "ds" and (self.cache_write or (self.input and not self.reported_usd))):
            raise ValueError("Invalid generator usage")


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


def load(path: Path, trials: list[Trial]):
    by = defaultdict(list)
    columns = fields(Request)
    with gzip.open(path, "rt", encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != [c.name for c in columns]:
            raise ValueError("Unknown request schema")
        for line in reader:
            r = Request(*(field.type(v) for field, v in zip(columns, line, strict=True)))
            by[r.attempt].append(r)
    indices = {key: i for i, key in enumerate(expected(), 1)}
    result = {}
    for t in trials:
        rows = by.pop(indices[t.key], [])
        reconcile(t, rows)
        result[t.key] = rows
    if by:
        raise ValueError("Requests outside the measured attempts")
    return result


def audit(trials, data):
    rows = [item for t in trials for item in data[t.key]]
    yield "# Model request audit"
    yield ""
    yield f"The [request ledger](requests.csv.gz) contains {len(rows):,} gateway POSTs across {len(trials):,} primary attempts. Recomputing the token counts, model costs, request counts, error counts and active times from these rows matches [trials.csv](trials.csv) within rounding. Attempts retain failed calls. No trial relies on a final agent cost summary."
    yield ""
    yield "## Generator routing"
    yield ""
    yield "All agents start with the same configured effort per model. Callosum can lower it after a reasoning-only reply exhausts the output allowance. OpenRouter selects the upstream provider. The table uses physical requests, so a long run can contribute many observations. A different provider mix or cache hit rate can affect both cost and speed."
    yield ""

    def routing():
        for route, effort in (("ds", "high"), ("sonnet", "medium")):
            for arm in ARMS:
                subset = [r for t in trials if t.arm == arm for r in data[t.key] if r.route == route]
                providers = Counter(p.backend or "unknown" for p in subset)
                levels = Counter(p.effort or "unspecified" for p in subset if p.effort != effort)
                summary = ", ".join(f"{n:,} {k}" for k, n in levels.most_common()) or "0"
                top = providers.most_common(3)
                yield [
                    LABEL[route],
                    LABEL[arm],
                    len(subset),
                    effort,
                    summary,
                    ", ".join(f"{k} ({n:,})" for k, n in top),
                    len(subset) - sum(n for _, n in top),
                ]

    yield from table(
        ["Model", "Agent", "POSTs", "Configured", "Other effort", "Most frequent providers", "Rest"], routing()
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
                    LABEL[t.model],
                    LABEL[t.arm],
                    r.route,
                    f"{r.duration_us / 1e6:.1f}",
                    f"${twin.usd:.7f}" if twin else "unknown",
                ]

        yield from table(["Panel", "Task", "Rep", "Generator", "Agent", "Route", "Gateway s", "Possible USD"], gaps())
    yield "## Reading the file"
    yield ""
    yield "`attempt` is the one-based position in `results.expected()`, the ordered [plan](plan.toml). Within an attempt, `number` counts requests by start time. `body` identifies the first identical payload in that attempt. It does not distinguish a retry from an intentional repeat. Times are microseconds relative to the first gateway request. `status` 0 means no response. Active time counts overlapping intervals once per system and can extend beyond the client’s exit. It differs from task wall time."
    yield ""
    yield "Input includes cache reads and writes. `reported_usd` is the upstream charge when supplied. For a zero field, use the [measurement rates](README.md#measurement). `recovered` marks a receipt obtained after a stream stopped. The ledger omits request and response text, payload hashes, credentials, provider IDs and absolute timestamps."
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    trials = read()
    data = load(HERE / "requests.csv.gz", trials)
    text = "\n".join(audit(trials, data))
    out = HERE / "routing.md"
    if args.check:
        if text != out.read_text(encoding="utf8"):
            raise SystemExit("Stale audit. Run python benchmarks/accounting.py")
    else:
        out.write_text(text, encoding="utf8")


if __name__ == "__main__":
    main()
