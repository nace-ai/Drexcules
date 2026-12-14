"""Ensure headline comparisons retain every failure, including slow and expensive ones."""

import unittest
from dataclasses import replace

from readme import END, START, response_times, update
from results import ALL_ARMS
from test_report import trial


class TestReadme(unittest.TestCase):
    def test_regenerate_once_and_keep_every_attempt(self):
        t = trial(s1_requests=12, s1_input=1000000, s1_output=3, model="ds")
        data = []
        for arm in ALL_ARMS:
            r = replace(t, arm=arm, s2_usd=30 if arm == "candidate" else 0.30)
            data.extend([r, replace(r, rep=2, passed=0, timeout=1, seconds=100, s2_usd=0.10)])
        doc = f"intro\n{START}\nold data\n{END}\nlinks"
        new = update(doc, data)
        self.assertTrue(new.startswith("intro\n"))
        self.assertTrue(new.endswith("\nlinks"))
        self.assertNotIn("old data", new)
        self.assertEqual(new.count("**1/2** · 2.08 passes/USD<br>0.24000 USD · 51.0 s"), 2)
        self.assertEqual(update(new, data), new)

    def test_previous_rows_cannot_stand_in_for_a_missing_latest_attempt(self):
        current, other = trial("revised"), trial("pi")
        for rows in (
            [trial("current"), other],
            [current, replace(other, task="different")],
            [current, current, other],
            [replace(current, missing=1), other],
        ):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "comparison"):
                update(f"{START}{END}", rows)

    def test_missed_status_stays_in_denominator_and_out_of_median(self):
        rows = [
            trial(arm, rep=rep, answer_s=duration, passed=int(rep == 1 and arm != "pi"))
            for arm in ALL_ARMS
            for rep, duration in [(1, 0.4), (2, 42)]
        ]
        [summary] = response_times(rows)
        self.assertEqual(summary[1:], ["DeepSeek", "0.40 s (1/2)", "— (0/2)"])

    def test_malformed_markers_do_not_replace_unrelated_sections(self):
        for doc in ["", START, END, START + START + END, END + START]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                update(doc, [])
