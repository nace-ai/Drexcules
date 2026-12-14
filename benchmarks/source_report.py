"""Check the coverage and accounting of the standalone source-location experiment."""

import argparse
import csv
import math
from dataclasses import dataclass
from statistics import mean, median

from locate import CASES
from report import LABEL, table
from results import DREX, HERE

PLAIN = {name for name, spec in CASES.items() if "prompt" in spec}
PRIVATE = {f"e{n:02}" for n in range(1, 13)}
VERIFIED = set(CASES) - PLAIN
GROUPS = {"Public questions": PLAIN, "All questions": PLAIN | PRIVATE, "Verified": VERIFIED}
NAMES = {**LABEL, "candidate": "First candidate"}


@dataclass(frozen=True)
class Location:
    task: str
    method: str
    build: str
    seconds: float
    index_s: float
    confidence: float | None
    shown: int
    first: int
    asks: int
    failures: int
    requests: int
    limited: int
    http_errors: int
    questions: int
    input: int
    output: int


def design():
    for task in sorted(PLAIN | PRIVATE | VERIFIED):
        for build in ("current", "candidate", "baseline"):
            yield task, "scout", build
            if build != "candidate" and task not in VERIFIED:
                yield task, "walk", build


def validate(rows):
    keys = set()
    for r in rows:
        key = r.task, r.method, r.build
        if key in keys:
            raise ValueError(f"Duplicate location attempt {key}")
        keys.add(key)
        if (r.confidence is None) != (r.method == "walk") or (r.confidence is not None and not 0 <= r.confidence <= 1):
            raise ValueError(f"Invalid probability {key}")
        if (
            not 0 <= r.first <= r.shown <= 1
            or not 0 <= r.limited <= r.http_errors <= r.requests
            or not 0 <= r.failures <= r.asks
            or r.seconds <= 0
            or any(isinstance(x, (int, float)) and (not math.isfinite(x) or x < 0) for x in vars(r).values())
        ):
            raise ValueError(f"Invalid result {key}")
    if keys != set(design()):
        raise ValueError("Missing or unexpected location attempts")


def read(path):
    rows = []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != list(Location.__annotations__):
            raise ValueError("Unexpected location columns")
        for line in reader:
            values = {}
            for k, kind in Location.__annotations__.items():
                if k == "confidence":
                    values[k] = float(line[k]) if line[k] else None
                else:
                    values[k] = kind(line[k])
            rows.append(Location(**values))
    validate(rows)
    return rows


def summary(rows, tasks):
    for method in ("scout", "walk"):
        for build in ("current", "candidate", "baseline"):
            rr = [r for r in rows if r.task in tasks and r.method == method and r.build == build]
            if not rr:
                continue
            sure = [r for r in rr if (r.confidence or 0) >= 0.9]

            def total(k, attempts=rr):
                return sum(getattr(r, k) for r in attempts)

            yield [
                NAMES[build],
                method,
                f"{total('shown')}/{len(rr)}",
                total("first"),
                f"{sum(r.shown for r in sure)}/{len(sure)}" if method == "scout" else "—",
                f"{median(r.seconds for r in rr):.2f}",
                f"{mean(r.seconds for r in rr):.2f}",
                f"{total('index_s'):.2f}",
                *(
                    total(k)
                    for k in (
                        "asks",
                        "failures",
                        "requests",
                        "limited",
                        "http_errors",
                        "questions",
                        "input",
                        "output",
                    )
                ),
                f"{total('input') * DREX / 1e6:.5f}",
            ]


def summarize(rows):
    validate(rows)
    yield "# Finding source without generating an answer"
    yield ""
    yield "Each [row](locations.csv) represents a fresh request to locate code. No generator, code change or grader runs. Only the evaluator has the target ranges. A hit means a displayed excerpt overlaps one of them. A confident hit uses the historical threshold of 0.9 on the highest candidate probability."
    yield ""
    yield "The 20 [public questions](locations.toml) concern HTTPX and Rich. All 32 include 12 more questions about a private project. The 40 Verified development issues include 13 from the uncertain search panel. For comparability the target includes patch context and the line just after each original hunk. Overlap can be incidental. See [the end-to-end runs](measurements.md) for actual success."
    yield ""
    yield "The scout runs the installed revision’s initial ranking with a 6,000-character budget. Walk runs the standalone tree search from a local index, even on easy questions. The two search methods run separately. Median search time excludes index building. Index time is summed once per source tree. Requests include retries and rate limits. Asks count logical batches. The money column prices reported input at $0.04 per million. All volume and cost columns are totals."
    yield ""
    for name, tasks in GROUPS.items():
        yield f"## {name}"
        yield ""

        yield from table(
            [
                "Build",
                "Method",
                "Hit",
                "First",
                "Hit when sure",
                "Median s",
                "Mean s",
                "Index s",
                "Asks",
                "Failed asks",
                "Requests",
                "429",
                "HTTP errors",
                "Questions",
                "In",
                "Out",
                "$",
            ],
            summary(rows, tasks),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = read(HERE / "locations.csv")
    text = "\n".join(summarize(rows)).rstrip() + "\n"
    path = HERE / "locations.md"
    if args.check:
        if path.read_text(encoding="utf-8") != text:
            raise SystemExit("Stale source location report")
    else:
        path.write_text(text, encoding="utf-8")
    print(len(rows), "standalone searches")


if __name__ == "__main__":
    main()
