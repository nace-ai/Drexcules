"""Write a standalone, offline comparison of the matched primary attempts."""

import argparse
import json
from pathlib import Path

from report import LABEL, SUITES
from results import ARMS, HERE, comparable, group, read

COLUMNS = (
    "panel",
    "task",
    "model",
    "arm",
    "rep",
    "passed",
    "timeout",
    "tests_fraction",
    "seconds",
    "usd",
    "fixed_usd",
    "legacy_usd",
    "s1_usd",
    "s2_usd",
    "s1_requests",
    "s2_requests",
    "s1_input",
    "s1_output",
    "s2_input",
    "s2_output",
    "cache_read",
    "rate_limited",
    "walks",
    "receipts",
    "compactions",
)


def page(trials) -> str:
    template = (HERE / "explorer.html.in").read_text(encoding="utf-8")
    if not trials:
        raise ValueError("No trials")
    for key, same in group(trials, "panel", "task", "model", "rep").items():
        if sorted(t.arm for t in same) != sorted(ARMS):
            raise ValueError(f"Incomplete comparison for {key}")
    payload = {
        "suites": SUITES,
        "labels": LABEL,
        "arms": ARMS,
        "columns": COLUMNS,
        "trials": [[getattr(t, k) for k in COLUMNS] for t in trials],
    }
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    marker = "<!-- MEASUREMENTS -->"
    if template.count(marker) != 1:
        raise ValueError("Missing or ambiguous data slot")
    return template.replace(marker, data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path, help="New .html file")
    args = p.parse_args()
    if args.destination.suffix != ".html" or args.destination.exists():
        p.error("Choose a new path ending in .html")
    html = page(comparable(read()))
    with args.destination.open("x", encoding="utf-8") as out:
        out.write(html)
    print(f"Open {args.destination.resolve().as_uri()} in a browser.")


if __name__ == "__main__":
    main()
