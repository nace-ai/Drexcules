"""Verify that the review diagnostic counts actions only after a low score."""

import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from patch_review import COLUMNS, Trace, describe, load, summarize


def review(p):
    return {"type": "decision", "name": "review", "probabilities": {"resolves": p}}


class PatchReview(unittest.TestCase):
    def test_no_return_on_exact_threshold(self):
        start = {"type": "s2_start"}
        self.assertEqual(summarize([start, review(0.85), start]), Trace((0.85,), 0, 0))
        self.assertEqual(summarize([review(0), start]), Trace((0,), 1, 0))
        self.assertEqual(summarize([{**review(0.1), "name": "move"}, start]), Trace((), 0, 0))

    def test_late_successful_direct_changes_only(self):
        start = {"type": "tool_start", "name": "edit"}
        done = {"type": "tool_done", "ok": True, "change": {"path": "example.py"}}
        call = {"type": "s2_start"}
        events = [
            call,
            {**start, "id": 0},
            review(0.84),
            call,
            {**start, "id": 1},
            {**start, "id": 2, "held": True},
            {**start, "id": 3, "name": "bash"},
            {**start, "id": 4, "name": "write"},
            {**start, "id": 5},
            {**start, "id": 6},
            *[{**done, "id": i} for i in (0, 1, 1, 2, 3, 4)],
            {**done, "id": 5, "ok": False},
            {**done, "id": 6, "change": None},
            call,
        ]
        self.assertEqual(summarize(events), Trace((0.84,), 2, 2, 1))

    def test_match_one_early_direct_edit_only(self):
        import hashlib

        edit = {"type": "tool_done", "ok": True, "id": "x", "change": {"path": "p.py", "preview": "Δ"}}
        later = {"type": "tool_start", "name": "bash", "id": "z"}
        digest = hashlib.sha256(("p.py" + chr(0) + "Δ").encode()).hexdigest()
        self.assertEqual(summarize([edit]).single_edit, digest)
        self.assertFalse(summarize([edit, edit]).single_edit)
        self.assertFalse(summarize([{**edit, "ok": False}]).single_edit)
        self.assertFalse(summarize([{**edit, "change": {"path": "p.py"}}]).single_edit)
        self.assertEqual(
            summarize([edit, review(0.2), later, {**later, "held": True}, edit]), Trace((0.2,), 0, 0, 1, digest)
        )
        self.assertEqual(summarize([edit, review(0.9), later]).shells, 0)

    def test_rows_match_the_condition_and_trial(self):
        trials = [
            SimpleNamespace(
                panel="diff_review",
                key=("diff_review", "issue", "sonnet", arm, 2),
                task="issue",
                arm=arm,
                s1_questions=2,
                passed=1,
            )
            for arm in ("revised", "review")
        ]
        a, b = trials
        default = [*a.key, "", 0, 0, 0, ""]
        reviewed = [*b.key, "0.8", 2, 1, 3, "a" * 64]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.csv"

            def read(*rows):
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows([COLUMNS, *rows])
                return load(trials, path)

            data = read(default, reviewed)
            self.assertEqual(data, {a.key: Trace((), 0, 0), b.key: Trace((0.8,), 2, 1, 3, "a" * 64)})
            self.assertIn("| `issue` | 1/1 | 1/1 | 1 | 1 | 2 | 1 |", list(describe(trials, data)))
            for rows in [
                [default],
                [default, reviewed, reviewed],
                [[*a.key, "0.9", 0, 0, 0, ""], reviewed],
                [[*a.key, "", 0, 0, 1, ""], reviewed],
                [default, [*b.key, "0.6", 0, 0, 0, "bad"]],
                [default, [*b.key, "0.6", 0, 0, -1, ""]],
                *[
                    [default, [*b.key, *values, 0, ""]]
                    for values in [
                        ("nan", 0, 0),
                        ("-0.1", 0, 0),
                        ("1.1", 0, 0),
                        ("0.85", 1, 0),
                        ("", 0, 1),
                        ("0.8", -1, 1),
                        ("0.6 0.1", 0, 0),
                        ("1 1 1", 0, 0),
                    ]
                ],
            ]:
                with self.subTest(rows=rows), self.assertRaises(ValueError):
                    read(*rows)
