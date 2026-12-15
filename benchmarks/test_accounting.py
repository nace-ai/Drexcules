"""Independent cost, retry and timing checks over a tiny anonymous gateway ledger."""

import csv
import gzip
import tempfile
import unittest
from dataclasses import astuple, fields, replace
from pathlib import Path

from accounting import Request, active, audit, load, rate_effects, reconcile, timing, verify_receipts
from results import expected
from test_report import trial
from usage import Receipt, observed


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

    def test_outside_time_uses_union_and_keeps_late_requests(self):
        clock = timing(self.t, self.rows)
        self.assertEqual(clock.gateway, 0.75)
        self.assertEqual(clock.outside_min, 1.25)
        self.assertFalse(clock.overrun)
        late = timing(replace(self.t, seconds=0.3), self.rows)
        self.assertTrue(late.overrun)
        self.assertEqual(late.gateway, 0.75)
        self.assertEqual(late.outside_min, 0)
        self.assertEqual(timing(self.t, []).outside_min, self.t.seconds)
        # Clock resolution can account for a few milliseconds of excess span.
        self.assertFalse(timing(replace(self.t, seconds=0.745), self.rows).overrun)
        idle = [self.first, replace(self.first, start_us=2_000_000)]
        split = timing(self.t, idle)
        self.assertTrue(split.overrun)
        self.assertEqual(split.outside_min, 1.4)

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

    def test_stream_cumulative_and_cached_counts(self):
        start = {
            "message": {
                "usage": {
                    "input_tokens": 4,
                    "cache_read_input_tokens": 70,
                    "cache_creation_input_tokens": 20,
                    "output_tokens": 1,
                }
            }
        }
        end = {"usage": {"output_tokens": 33, "input_tokens": None, "cost": 0}}
        self.assertEqual(
            observed("sonnet", [start, end, end]),
            {"input": 94, "output": 33, "cache_read": 70, "cache_write": 20, "reported_usd": 0},
        )
        ds = {
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 77,
                "prompt_tokens_details": {"cached_tokens": 42},
                "cost": 0.005,
            }
        }
        self.assertEqual(
            observed("ds", [ds, ds]),
            {"input": 100, "output": 77, "cache_read": 42, "cache_write": 0, "reported_usd": 0.005},
        )
        self.assertEqual(observed("drex", [{"usage": {"input_tokens": 101, "output_tokens": 1}}])["input"], 101)
        self.assertEqual(observed("ds", [{"error": {"code": 429}}])["input"], 0)
        with self.assertRaises(ValueError):
            observed("sonnet", [{"usage": {"cache_creation": {"ephemeral_1h_input_tokens": 1}}}])
        with self.assertRaises(ValueError):
            observed("ds", [{"usage": {"prompt_tokens_details": {"cache_write_tokens": 2}}}])

    def test_receipt_matches_only_the_intended_call(self):
        req = self.rows[-1]
        receipt = Receipt(req.attempt, req.number, req.input, req.output, req.cache_read, req.usd)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "receipts.csv"

            def write(*records):
                with path.open("w", newline="") as f:
                    csv_writer = csv.writer(f)
                    csv_writer.writerow(field.name for field in fields(Receipt))
                    csv_writer.writerows(map(astuple, records))

            data = {self.t.key: self.rows}
            write(receipt)
            self.assertEqual(verify_receipts(path, data), {(req.attempt, req.number): receipt})
            for case in [
                [],
                [receipt, receipt],
                [replace(receipt, number=1)],
                [replace(receipt, cache_read=0)],
                [replace(receipt, usd=0.329)],
            ]:
                write(*case)
                with self.assertRaises(ValueError):
                    verify_receipts(path, data)

    def test_zero_token_charge_requires_a_matching_deepseek_receipt(self):
        req = replace(self.rows[-1], reported_usd=0, recovered=0)
        self.assertEqual(req.usd, 0)
        reconcile(replace(self.t, s2_usd=0, recovered=0), [*self.rows[:-1], req])
        receipt = Receipt(req.attempt, req.number, req.input, req.output, req.cache_read, 0.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipts.csv"
            data = {self.t.key: [req]}

            def check(*rows):
                with path.open("w", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(f.name for f in fields(Receipt))
                    writer.writerows(map(astuple, rows))
                return verify_receipts(path, data)

            self.assertEqual(check(receipt), {(req.attempt, req.number): receipt})
            with self.assertRaises(ValueError):
                check()
            for change in (dict(usd=1e-10), dict(usd=-1e-10), dict(usd=0.33), dict(output=req.output - 1)):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    check(replace(receipt, **change))
            with self.assertRaises(ValueError):
                receipt.verify(replace(req, route="sonnet"))

    def test_missing_charge_and_explicit_zero_are_distinct(self):
        usage = {"prompt_tokens": 6806, "completion_tokens": 113}
        with self.assertRaises(ValueError):
            observed("ds", [{"usage": usage}])
        result = observed("ds", [{"usage": {**usage, "cost": 0}}])
        self.assertEqual((result["input"], result["output"], result["reported_usd"]), (6806, 113, 0))

    def test_charges_are_checked_separately_for_each_panel_and_agent(self):
        from accounting import receipt_coverage

        a = trial("revised", panel="swe-12")
        b = replace(a, panel="swe-24")
        c = replace(a, arm="pi")
        excluded = replace(c, panel="tb-fast")
        frozen = replace(a, arm="current")

        def charge(i, price, recovered=0):
            return replace(self.rows[-1], attempt=i, number=1, reported_usd=price, recovered=recovered)

        ledger = {
            a.key: [self.first, charge(1, 0.05), charge(2, 0.20), charge(3, 0.20)],
            b.key: [charge(4, 0.50, 1), charge(5, 0.10)],
            c.key: [charge(6, 0.30), charge(7, 0.20)],
        }
        # A tied maximum counts once. Recovered calls and unverified maxima count only in denominators.
        checked = {(i, 1) for i in (2, 4, 5, 7)}
        self.assertEqual(
            list(receipt_coverage([a, b, c, excluded, frozen], ledger, checked)),
            [
                ["Drexon", "DeepSeek", "2/5", "0.300000 / 1.050000", "1/2"],
                ["pi", "DeepSeek", "1/2", "0.200000 / 0.500000", "0/1"],
            ],
        )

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
