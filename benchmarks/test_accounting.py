"""Independent cost, retry and timing checks over a tiny anonymous gateway ledger."""

import csv
import gzip
import tempfile
import unittest
from dataclasses import astuple, fields, replace
from pathlib import Path

from accounting import Request, active, audit, load, rate_effects, reconcile
from results import expected
from test_report import trial


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.t = trial(
            s1_input=3000,
            s1_output=50,
            s1_requests=3,
            s1_questions=12,
            http_errors=1,
            s2_output=1000,
            s2_usd=0.33,
            cache_read=75000,
            recovered=1,
            s1_active_s=0.4,
            s2_active_s=0.45,
        )
        attempt = list(expected()).index(self.t.key) + 1
        self.first = Request(attempt, 1, 1, 0, 300000, 0, "drex", "", "", 4, 0, 0, 0, 0, 0, 0)
        self.rows = [
            self.first,
            replace(self.first, number=2, start_us=100000, status=200, input=1000, output=30),
            replace(
                self.first, number=3, body=3, start_us=120000, duration_us=100000, status=200, input=2000, output=20
            ),
            Request(attempt, 4, 4, 300000, 450000, 200, "ds", "one", "high", 0, 1000000, 1000, 75000, 0, 0.33, 1),
        ]

    def test_retry_inside_a_trial_and_overlap_across_systems(self):
        reconcile(self.t, self.rows)
        self.assertAlmostEqual(0.75, active(self.rows))
        self.assertAlmostEqual(self.t.usd, sum(r.usd for r in self.rows))
        self.assertAlmostEqual(0.33012, self.t.usd)
        self.assertNotAlmostEqual(self.t.usd, self.t.fixed_usd)
        report = "\n".join(audit([self.t], {self.t.key: self.rows}))
        self.assertIn("$0.0000400", report)
        self.assertIn("4 gateway POSTs", report)

    def test_limits_remove_pairs_without_leaking_between_agents_or_tasks(self):
        rows = [
            trial(
                arm,
                rep=rep,
                task=task,
                seconds=60 if rep == 1 else 10,
                rate_limited=5 if arm == "baseline" and task == "status" and rep == 1 else 0,
            )
            for task in ("status", "steer")
            for rep in (1, 2)
            for arm in ("current", "baseline", "pi")
        ]
        all_rows, quiet, complete = list(rate_effects(rows))
        self.assertEqual(all_rows[2:6], ["Previous", "All", 2, "4/4 vs 4/4"])
        self.assertEqual(quiet[4:6], [2, "3/3 vs 3/3"])
        self.assertEqual(quiet[-1], "26.7 vs 26.7")
        self.assertEqual(complete[4:6], [1, "2/2 vs 2/2"])
        self.assertEqual(complete[-1], "35.0 vs 35.0")
        self.assertEqual(list(rate_effects(rows[:3]))[-1][-1], "— vs —")
        with self.assertRaises(ValueError):
            list(rate_effects(rows[1:]))

    def test_inclusive_input_is_priced_once_for_messages(self):
        sonnet = replace(self.rows[-1], route="sonnet", effort="medium", cache_write=5000, reported_usd=0)
        expected_cost = (920000 * 2 + 75000 * 0.1 + 5000 * 2.5 + 1000 * 10) / 1e6
        t = replace(self.t, model="sonnet", cache_write=5000, s2_usd=expected_cost)
        reconcile(t, [*self.rows[:-1], sonnet])
        self.assertAlmostEqual(sonnet.usd, expected_cost)

    def test_reject_bad_counts_timing_or_charges(self):
        for index, change in [
            (0, {"status": 429}),
            (1, {"duration_us": 800000}),
            (1, {"questions": 1}),
            (1, {"number": 4}),
            (1, {"body": 3}),
            (1, {"cache_write": 3}),
            (3, {"cache_read": 1000001}),
            (3, {"reported_usd": float("nan")}),
            (3, {"reported_usd": 0}),
            (3, {"reported_usd": 0.31}),
            (3, {"start_us": 70000}),
            (3, {"route": "sonnet"}),
            (3, {"recovered": 0}),
        ]:
            edited = list(self.rows)
            edited[index] = replace(edited[index], **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                reconcile(self.t, edited)

    def test_misplaced_or_extra_requests_must_not_disappear(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "requests.csv.gz"

            def write(rows):
                with gzip.open(path, "wt", encoding="utf8", newline="") as out:
                    writer = csv.writer(out)
                    writer.writerow(c.name for c in fields(Request))
                    writer.writerows(map(astuple, rows))

            write(self.rows)
            self.assertEqual(load(path, [self.t]), {self.t.key: self.rows})
            for wrong in [
                self.rows[:-1],
                [*self.rows, self.rows[0]],
                [*self.rows, replace(self.first, attempt=100000)],
            ]:
                write(wrong)
                with self.assertRaises(ValueError):
                    load(path, [self.t])
