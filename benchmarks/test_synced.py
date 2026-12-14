"""The simultaneous-start sensitivity check has its own complete set of attempts and times."""

import csv
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import synchronized as sync
from test_report import trial


class TestSynchronized(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "starts.csv"
        self.trials = [
            trial(arm, panel=panel, task=task, rep=rep, model=model) for panel, task, model, arm, rep in sync.design()
        ]
        self.starts = [[*r.key[:3], 1500, 2000, 0] for r in self.trials if r.arm == "current"]

    def load(self):
        with self.path.open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(sync.COLUMNS)
            writer.writerows(self.starts)
        return sync.load(self.trials, self.path)

    def test_spread_in_milliseconds(self):
        self.assertEqual(len(self.trials), 516)
        self.assertEqual(self.load(), [2.0] * 172)

    def test_cannot_compare_launches_across_different_workflows(self):
        from unittest.mock import patch

        with patch.dict(sync.FOLLOWUP, revision="0" * 40), self.assertRaisesRegex(ValueError, "same revision"):
            list(sync.render([], [], [1]))

    def test_no_cross_panel_replacements(self):
        self.trials[0] = replace(self.trials[0], panel="swe-24")
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            self.load()

    def test_missing_and_duplicate_offsets(self):
        row = self.starts.pop()
        with self.assertRaisesRegex(ValueError, "Missing launches"):
            self.load()
        self.starts.extend([row, row])
        with self.assertRaisesRegex(ValueError, "Invalid launch"):
            self.load()

    def test_negative_or_missing_zero(self):
        for value in (-5, 50):
            self.starts[0][-1] = value
            with self.assertRaisesRegex(ValueError, "Invalid launch"):
                self.load()
