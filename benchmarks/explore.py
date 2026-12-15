"""Write a standalone, offline comparison of the matched benchmark attempts."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from accounting import load, timing
from report import DRAWS, LABEL, SUITES, paired
from results import ALL_ARMS, ARMS, FOLLOWUP, HERE, comparable, group, headline, measured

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
    "s1_active_s",
    "s2_active_s",
    "s1_questions",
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


def archive_pairs(trials):
    """Show the frozen build as an extra comparator only where a later trial exists."""
    revised = any(t.arm == "revised" for t in trials)
    for key, same in group(trials, "panel", "task", "model", "rep").items():
        has_new = revised and key[0] not in FOLLOWUP["exclude"]
        expected = ALL_ARMS if has_new else ARMS
        if sorted(t.arm for t in same) != sorted(expected):
            raise ValueError(f"Incomplete comparison for {key}")
        for t in same:
            if has_new and t.arm in {"revised", "current"}:
                yield t, replace(t, arm="current" if t.arm == "revised" else "frozen")
            else:
                yield t, t


def display(trials):
    return (view for _, view in archive_pairs(trials))


def intervals(trials):
    """Resample entire tasks, including repeated attempts and failures, with the report's estimator."""
    output = {}
    for title, panels in SUITES.items():
        subset = [t for t in trials if t.panel in panels]
        if not subset:
            continue
        output[title] = {
            model: {price: paired(rows, "pi", cost=price) for price in ("usd", "fixed_usd", "legacy_usd")}
            for (model,), rows in group(subset, "model").items()
        }
    return output


def page(trials, *, archive=False, requests=None) -> str:
    template = (HERE / "explorer.html.in").read_text(encoding="utf-8")
    if not trials:
        raise ValueError("No trials")
    if archive:
        pairs = list(archive_pairs(trials))
        revised = any(t.arm == "frozen" for _, t in pairs)
        arms = [*ARMS, "frozen"] if revised else ARMS
    else:
        pairs = [(t, replace(t, arm="current") if t.arm == FOLLOWUP["arm"] else t) for t in headline(trials)]
        revised = True
        arms = ("current", "pi")

    # Request IDs use the original ledger build, even when the display label changes.
    def row(raw, view):
        result = [getattr(view, k) for k in COLUMNS]
        if requests is None:
            return [*result, None, None]
        clock = timing(raw, requests[raw.key])
        return [*result, clock.gateway, clock.outside_min]

    trials = [view for _, view in pairs]
    panels = {t.panel for t in trials}
    labels = {**LABEL, "frozen": "Frozen"}
    suites = {name: group for name, group in SUITES.items() if panels.intersection(group)}
    first = next(
        (
            name
            for panel in ("swe-extra", "swe-24")
            if panel in panels
            for name, group in suites.items()
            if panel in group
        ),
        next(iter(suites)),
    )
    payload = {
        "suites": suites,
        "first": first,
        "labels": {k: labels[k] for k in (*arms, "ds", "sonnet")},
        "arms": arms,
        "version": FOLLOWUP["revision"][:7] if revised else "e5003e8",
        "columns": (*COLUMNS, "gateway_s", "outside_min_s"),
        "draws": DRAWS,
        "intervals": {} if archive else intervals(trials),
        "trials": [row(raw, view) for raw, view in pairs],
    }
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    marker = "<!-- MEASUREMENTS -->"
    if template.count(marker) != 1:
        raise ValueError("Missing or ambiguous data slot")
    rex = (HERE.parent / "docs/assets/rex-light.svg").read_text(encoding="utf-8")
    return template.replace("<!-- REX -->", rex).replace(marker, data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path, help="New .html file")
    p.add_argument("--archive", action="store_true", help="Also show historical builds and stopped panels")
    args = p.parse_args()
    if args.destination.suffix != ".html" or args.destination.exists():
        p.error("Choose a new path ending in .html")
    data = measured()
    html = page(comparable(data), archive=args.archive, requests=load(HERE / "requests.csv.gz", data))
    with args.destination.open("x", encoding="utf-8") as out:
        out.write(html)
    print(f"Open {args.destination.resolve().as_uri()} in a browser.")


if __name__ == "__main__":
    main()
