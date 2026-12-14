"""Did the controller see a test command finish before dispatching an edit and schedule another afterwards?"""

import csv
import re
from typing import NamedTuple

from verified import test_path

COLUMNS = ["panel", "task", "model", "arm", "rep", "cue", "edits", "calls", "before", "after"]
INSTRUCTION = "The user requested a before and after comparison."
RELAY = re.compile(r"(?:^|[\s;&|])swe-exec(?:\s|$)")


class Sequence(NamedTuple):
    cue: int
    edits: int
    calls: int
    before: int
    after: int


def sequence(events, submitted):
    """Measure separate dispatches. A start event logs scheduling, possibly before a dependency completes."""
    starts = {}
    edits = []
    calls = []
    cue = False
    source = {name for name in submitted if not test_path(name)}
    for i, event in enumerate(events):
        kind = event["type"]
        if kind == "s2_start":
            cue |= INSTRUCTION in event.get("cue", "")
        if kind == "tool_start" and not event.get("held"):
            starts[event["id"]] = (i, event)
        if kind != "tool_done" or (pair := starts.pop(event["id"], None)) is None:
            continue
        start, tool = pair
        if tool["name"] == "bash" and RELAY.search(tool["summary"]):
            calls.append((start, i))
        if (
            tool["name"] in ("edit", "write")
            and event["ok"]
            and (change := event.get("change"))
            and change["path"].removeprefix("./") in source
        ):
            edits.append((start, i))
    before = after = 0
    if edits:
        first = min(start for start, end in edits)
        last = max(end for start, end in edits)
        before = sum(end < first for start, end in calls)
        after = sum(start > last for start, end in calls)
    return Sequence(int(cue), len(edits), len(calls), before, after)


def load(trials, path):
    expected = {t.key for t in trials if t.panel.startswith("before")}
    records = {}
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.reader(source)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected test relay columns")
        for panel, task, model, arm, rep, *counts in reader:
            key = (panel, task, model, arm, int(rep))
            if key not in expected or len(counts) != 5:
                raise ValueError(f"Unexpected test relay record for {key}")
            expected.remove(key)
            s = Sequence(*map(int, counts))
            if (
                min(s) < 0
                or s.cue > 1
                or (s.cue and arm == "control")
                or s.before + s.after > s.calls
                or (not s.edits and (s.before or s.after))
            ):
                raise ValueError(f"Inconsistent test relay counts for {key}")
            records[key] = s
    if expected:
        raise ValueError(f"Missing test relay record for {min(expected)}")
    return records


def summary(trials, records):
    rows = [records[t.key] for t in trials]
    return [
        len(rows),
        sum(r.cue for r in rows),
        sum(bool(r.edits) for r in rows),
        sum(bool(r.calls) for r in rows),
        sum(bool(r.before) for r in rows),
        sum(bool(r.after) for r in rows),
        sum(bool(r.before and r.after) for r in rows),
    ]
