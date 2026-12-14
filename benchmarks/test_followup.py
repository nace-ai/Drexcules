"""The second run must retain regressions and can never change the Terminal-Bench cutoff."""

import unittest
from dataclasses import replace

from accounting import rate_effects
from results import comparable, expected, followup, latest, measured_keys, revised_keys
from test_report import trial


def build(keys):
    return [trial(a, panel=p, task=t, model=m, rep=r, passed=int(a != "revised")) for p, t, m, a, r in keys]


class Followup(unittest.TestCase):
    def test_request_positions_are_stable_and_distinct(self):
        rows = list(measured_keys())
        self.assertEqual(len(rows), 3852)
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(rows[:3100], list(expected()))
        self.assertEqual(rows[3100:], list(revised_keys()))
        self.assertFalse(any(p.startswith("tb-") for p, *_ in rows[3100:]))

    def test_missing_or_unpriced_attempts_never_fall_back(self):
        rows = build(revised_keys())
        self.assertEqual(followup(reversed(rows)), rows)
        for invalid in (rows[1:], [*rows, rows[0]], [*rows[1:], rows[-1]], [replace(rows[0], missing=1), *rows[1:]]):
            with self.assertRaises(ValueError):
                followup(invalid)

    def test_latest_includes_all_regressions_and_no_new_terminal_results(self):
        all_rows = build(measured_keys())
        results = latest(all_rows)
        self.assertEqual(len(results), 3100)
        self.assertEqual(len(comparable(results)), 3048)
        self.assertEqual([t.key for t in results], list(expected()))
        for i, t in enumerate(results):
            if t.arm == "current" and not t.panel.startswith("tb-"):
                self.assertEqual(t.passed, 0)
                self.assertEqual(all_rows[i].passed, 1)
            else:
                self.assertIs(t, all_rows[i])
        with self.assertRaises(ValueError):
            latest(all_rows[1:])

    def test_rate_filter_never_mixes_the_two_builds(self):
        rows = [
            trial(a, rate_limited=int(a == "baseline"), passed=int(a != "revised"))
            for a in ("current", "revised", "baseline", "pi")
        ]
        self.assertEqual(next(rate_effects(rows))[5], "1/1 vs 1/1")
        self.assertEqual(next(rate_effects(rows, reference="revised"))[5], "0/1 vs 1/1")
