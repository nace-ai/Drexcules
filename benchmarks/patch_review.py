"""Trace what happens when an optional System 1 review questions an edit."""

import csv
from typing import NamedTuple

from report import table
from results import group

COLUMNS = ["panel", "task", "model", "arm", "rep", "scores", "starts_after_low", "edits_after_low"]
LOW = 0.85


class Trace(NamedTuple):
    scores: tuple[float, ...]
    starts: int
    edits: int

    @property
    def low(self):
        return sum(p < LOW for p in self.scores)


def summarize(events):
    """Record review results, not move proposals. A low score can send the work back once."""
    scores = []
    starts = edits = 0
    pending = set()
    for e in events:
        if e["type"] == "decision" and e["name"] == "review":
            scores.append(e["probabilities"]["resolves"])
        if not scores or scores[-1] >= LOW:
            continue
        if e["type"] == "s2_start":
            starts += 1
        if e["type"] == "tool_start" and e["name"] in {"edit", "write"} and not e.get("held"):
            pending.add(e["id"])
        if e["type"] == "tool_done" and e["id"] in pending:
            pending.remove(e["id"])
            if e["ok"] and e.get("change"):
                edits += 1
    return Trace(tuple(scores), starts, edits)


def load(trials, path):
    remaining = {t.key: t for t in trials if t.panel == "diff_review"}
    records = {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        if next(rows, None) != COLUMNS:
            raise ValueError("Unexpected review columns")
        for panel, task, model, arm, rep, scores, starts, edits in rows:
            key = (panel, task, model, arm, int(rep))
            if key not in remaining:
                raise ValueError(f"Unexpected review record {key}")
            t = remaining.pop(key)
            r = Trace(tuple(map(float, scores.split())), int(starts), int(edits))
            if (
                (r.scores and arm != "review")
                or len(r.scores) > t.s1_questions
                or any(not 0 <= p <= 1 for p in r.scores)
                or any(p < LOW for p in r.scores[:-1])
                or min(r.starts, r.edits) < 0
                or (not r.low and (r.starts or r.edits))
            ):
                raise ValueError(f"Inconsistent review record {key}")
            records[key] = r
    if remaining:
        raise ValueError(f"Missing review record {min(remaining)}")
    return records


def describe(rows, records):
    yield "The [plan](review.md) selected two regressions and two comparison issues after seeing the primary"
    yield "grades. Each setting uses the same measured build and fresh attempts. The first two columns after"
    yield "the issue give passes. The remaining columns count [events](review.csv) with review enabled."
    yield "Low means a score below 0.85. Later starts count generations launched after that score. Later edits"
    yield "count successful direct edits or writes after it. Shell changes are outside that count. Runs can"
    yield "diverge before the review, so a grade difference alone cannot establish that a review changed a fix."
    yield ""

    def passed(attempts):
        return f"{sum(t.passed for t in attempts)}/{len(attempts)}"

    def per_issue():
        for (task,), attempts in group(rows, "task").items():
            arms = group(attempts, "arm")
            checks = [records[t.key] for t in arms["review",]]
            yield [
                f"`{task}`",
                passed(arms["revised",]),
                passed(arms["review",]),
                sum(len(r.scores) for r in checks),
                sum(r.low for r in checks),
                sum(r.starts for r in checks),
                sum(r.edits for r in checks),
            ]

    yield from table(["Issue", "Default", "Review", "Scores", "Low", "Later starts", "Later edits"], per_issue())
