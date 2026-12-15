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
        self.starts = []
        for key, order in sync.launch_order():
            self.starts.append([*key, *(order.index(arm) * 1000 for arm in sync.ARMS)])

    def load(self):
        with self.path.open("w", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(sync.COLUMNS)
            writer.writerows(self.starts)
        return sync.load(self.trials, self.path)

    def test_launch_plan_and_recorded_order(self):
        self.assertEqual(len(self.trials), 516)
        self.assertEqual([max(v.values()) for v in self.load().values()], [2000] * 172)
        self.assertEqual(
            self.starts[:3],
            [
                ["code", "add_info", "ds", 0, 1000, 2000],
                ["code", "add_info", "sonnet", 2000, 0, 1000],
                ["code", "calc_bug", "sonnet", 2000, 0, 1000],
            ],
        )
        self.starts[0][-2:] = [2000, 1000]
        with self.assertRaisesRegex(ValueError, "launch order"):
            self.load()

    def test_exclude_only_whole_groups_strictly_over_one_second(self):
        self.assertEqual(list(sync.timing(self.trials, self.load())), [])
        self.starts[0][-1] = 1_000_000
        self.assertEqual(list(sync.timing(self.trials, self.load())), [])
        self.starts[0][-1] += 1
        lines = list(sync.timing(self.trials, self.load()))
        self.assertIn("| add_info | DeepSeek | 0.0 | 1.0 | 1000.0 |", lines)
        self.assertIn("| Everyday coding | DeepSeek | All | 14 | 2.00 | 2.00 | 2.00 |", lines)
        self.assertIn("| Everyday coding | DeepSeek | Within 1 s | 13 | 2.00 | 2.00 | 2.00 |", lines)
        self.assertNotIn("Sonnet", " ".join(lines))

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
            self.starts[0][-3] = value
            with self.assertRaisesRegex(ValueError, "Invalid launch"):
                self.load()
