"""The diagnostic uses an actual refusal to stop, paired tool results and one record per attempt."""

import csv
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from stopping import COLUMNS, Continuation, LaterCost, continuation, later_cost, load


class TestStopping(unittest.TestCase):
    def test_first_rejection_only(self):
        gate = {"type": "decision", "name": "sure", "probabilities": {"done": 0.5, "bar": 0.9}}
        wrong_bar = {"done": 0.7, "bar": 0.8}
        events = [
            {**gate, "name": "move", "action": "done", "t": 0.0},
            {**gate, "probabilities": wrong_bar, "t": 0.1},
            {**gate, "probabilities": {"done": 0.9, "bar": 0.9}, "t": 0.2},
            {**gate, "probabilities": {"done": 0.4999, "bar": 0.9}, "t": 0.3},
            {**gate, "probabilities": {"speak": 0.7, "bar": 0.9}, "t": 0.4},
            {"type": "s2_start", "t": 1.0},
            {**gate, "t": 1.2},
            {"type": "s2_start", "t": 1.3},
            {**gate, "t": 1.4},
            {"type": "s2_start", "t": 1.5},
            {"type": "finished", "t": 1.6},
        ]
        self.assertEqual(continuation(events, []), Continuation(0.5, 0.4, 3, 2, 0))
        self.assertEqual(continuation(events[:6], []), Continuation(0, 0, 1, 0, 0))

    def test_only_new_direct_changes_in_final_patch(self):
        start = {"type": "tool_start", "name": "edit", "t": 0}
        done = {"type": "tool_done", "ok": True, "change": {"path": "./file.py"}, "t": 1}
        events = [
            {**start, "id": 0},
            {"type": "decision", "name": "sure", "probabilities": {"done": 0.63, "bar": 0.9}, "t": 0},
            *[{**start, "id": i} for i in range(1, 5)],
            {**start, "id": 5, "held": True},
            {**start, "id": 6, "name": "bash"},
            {**start, "id": 7, "name": "write"},
            {**done, "id": 0},
            {**done, "id": 3, "ok": False},
            {**done, "id": 2, "change": {"path": "scratch.py"}},
            {**done, "id": 4, "change": {"path": "tests/spec.py"}},
            *[{**done, "id": i} for i in (1, 5, 6, 7, 7)],
        ]
        self.assertEqual(continuation(events, ["file.py", "tests/spec.py"]), Continuation(0.63, 1, 0, 0, 2))

    def test_generation_order_bounds_later_spending_without_aligning_clocks(self):
        def call(at, usd, model="drex"):
            return SimpleNamespace(start_us=at, duration_us=1, usd=usd, route=model, status=200)

        rows = [call(1, 1), call(2, 2, "ds"), call(3, 4), call(4, 8, "ds"), call(5, 16)]
        obs = Continuation(0.63, 2, 2, 1, 0)
        self.assertEqual(later_cost(obs, rows), LaterCost(8, 16, 20))
        self.assertEqual(later_cost(obs._replace(later=2), rows), LaterCost(10, 20, 21))
        self.assertEqual(later_cost(obs._replace(later=0), rows), LaterCost(0, 0, 16))
        self.assertEqual(later_cost(Continuation(0, 0, 2, 0, 0), rows), LaterCost(0, 0, 0))
        self.assertEqual(later_cost(obs._replace(later=0, starts=0), [rows[0]]), LaterCost(0, 0, 1))
        rows[0].start_us = 2
        rows[-1].start_us = 4
        self.assertEqual(later_cost(obs, rows), LaterCost(8, 0, 21))

    def test_refuse_to_attribute_calls_if_receipts_cannot_be_matched(self):
        obs = Continuation(0.7, 2, 2, 1, 0)
        r = SimpleNamespace(start_us=0, duration_us=2, usd=1, route="ds", status=200)
        with self.assertRaisesRegex(ValueError, "per generation"):
            later_cost(obs, [r])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            later_cost(obs, [r, r])
        r.status = 429
        with self.assertRaisesRegex(ValueError, "successful"):
            later_cost(obs, [r, r])

    def test_ledgers_cannot_hide_an_attempt_or_move_a_rejection_to_the_lower_threshold(self):
        key = ("finish", "issue", "ds", "revised", 1)
        alt = (*key[:3], "early", 1)
        trials = [SimpleNamespace(key=k, panel=k[0], seconds=4) for k in (key, alt)]
        observed = Continuation(0.63, 2, 3, 1, 1)
        other = Continuation(0, 0, 2, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"

            def read(*rows):
                with path.open("w", newline="") as out:
                    csv.writer(out).writerows([COLUMNS, *rows])
                return load(trials, path)

            a, b = (*key, *observed), (*alt, *other)
            self.assertEqual(read(a, b), {key: observed, alt: other})
            for rows in [(a,), (a, a, b), (a, (*alt, *observed))]:
                with self.assertRaises(ValueError):
                    read(*rows)
            for changes in (
                dict(seconds=float("nan")),
                dict(seconds=7),
                dict(probability=0.9),
                dict(later=4),
                dict(probability=0),
            ):
                with self.assertRaises(ValueError):
                    read((*key, *observed._replace(**changes)), b)
