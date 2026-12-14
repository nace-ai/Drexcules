"""Ensure headline comparisons retain every failure, including slow and expensive ones."""

import unittest
from dataclasses import replace

from readme import END, START, outcome, response_times, update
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
        self.assertEqual(new.count("**1/2**&ensp;2.08/&#36;<br>24¢&ensp;51.0s"), 2)
        self.assertEqual(update(new, data), new)

    def test_subcent_prices_and_free_trials(self):
        self.assertEqual(outcome([trial(s2_usd=0.0009)]), "**1/1**&ensp;1,111/&#36;<br>0.09¢&ensp;2.0s")
        self.assertIn("&lt;0.001¢", outcome([trial(s2_usd=1e-6)]))
        self.assertEqual(outcome([trial(s2_usd=0)]), "**1/1**&ensp;—<br>0¢&ensp;2.0s")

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


class TaskComparison(unittest.TestCase):
    def test_equal_weight_means_instead_of_averaging_ratios(self):
        from comparison import equal_weight

        # A succeeds twice and B fails four times. Each issue counts once.
        rows = [trial("revised", task="a", rep=r, s2_usd=0.10, seconds=1) for r in range(1, 3)] + [
            trial("revised", task="b", rep=r, passed=0, s2_usd=0.26, s1_input=1000000, seconds=7) for r in range(1, 5)
        ]
        self.assertEqual(equal_weight(rows), [1, 0, 1, "50.0%", "2.50", "0.20000", "4.0"])
        rows.append(trial("revised", task="b", rep=5, s2_usd=0.30))
        self.assertEqual(equal_weight(rows)[:5], [1, 1, 0, "60.0%", "3.00"])

    def test_timing_includes_slow_failures_in_nearest_rank(self):
        from comparison import tails

        rows = [trial("pi", rep=i, seconds=i, passed=int(i < 9), timeout=int(i == 10)) for i in range(10, 0, -1)]
        self.assertEqual(tails(rows), [10, "5.5", "9.0", "10.0", 1, "0.60000"])
        self.assertEqual(tails(rows[:1]), [1, "10.0", "10.0", "10.0", 1, "0.30000"])

    def test_influence_removes_the_entire_task_from_both_agents(self):
        from comparison import leave_one_out

        rows = [
            trial(arm, task=name, rep=rep, passed=passed, seconds=seconds, s2_usd=cost)
            for arm, name, reps, passed, seconds, cost in [
                ("revised", "fast", 2, 1, 1, 0.25),
                ("pi", "fast", 2, 0, 4, 0.50),
                ("revised", "slow", 1, 0, 14, 0.75),
                ("pi", "slow", 1, 1, 4, 0.50),
            ]
            for rep in range(1, reps + 1)
        ]
        self.assertEqual(
            leave_one_out(rows), ["-100.0 to +100.0", "-2.00 to +4.00", "-0.25000 to +0.25000", "-3.0 to +10.0"]
        )
        self.assertEqual(leave_one_out(rows[-2:]), [])
        rows[-1] = replace(rows[-1], s2_usd=0)
        self.assertEqual(leave_one_out(rows)[1], "—")

    def test_traffic_totals_include_retry_batches_and_failed_attempts(self):
        from comparison import traffic

        first = trial("revised", s1_requests=2, s1_questions=15, s1_input=1000000, s2_output=21, s2_usd=0.36)
        failed = trial("revised", rep=2, passed=0, s1_requests=1, s1_questions=3, s1_output=23, s2_requests=3)
        pi = [trial("pi", s2_output=1), trial("pi", rep=2, s2_requests=2)]
        self.assertEqual(
            list(traffic([first, failed], pi)),
            ["3", "6.00", "5.7", "4 / 3", "7 / 3", "3,000,000 / 2,000,000", "44 / 1"],
        )
        self.assertEqual(list(traffic([trial("revised")], pi[:1]))[1], "—")

    def test_count_differences_by_task_and_include_tied_failures(self):
        from comparison import contributions, render

        rows = []
        for name, hits, pi in (("ahead", 4, 1), ("even", 0, 0), ("behind", 0, 2)):
            for arm, count in (("current", 4), ("revised", hits), ("pi", pi)):
                for i in range(4):
                    rows.append(
                        trial(
                            arm,
                            task=name,
                            rep=i + 1,
                            passed=int(i < count),
                            s1_input=1000000 if arm == "revised" else 0,
                        )
                    )
        self.assertEqual(contributions(rows), [1, 1, 1, 3, 2])
        doc = "\n".join(render(rows))
        self.assertIn("0.48000 | 3.60000 | 4.08000 | 3.60000 | 24.0 / 24.0", doc)
        self.assertIn("`ahead` | 4/4 | 1/4 | +3 | 0.34000 / 0.30000", doc)
        self.assertIn("`even` | 0/4 | 0/4 | 0", doc)
        self.assertIn("`behind` | 0/4 | 2/4 | -2", doc)
        self.assertLess(doc.index("`behind`"), doc.index("`ahead`"))
        with self.assertRaisesRegex(ValueError, "comparison"):
            list(render(rows[:-1]))
