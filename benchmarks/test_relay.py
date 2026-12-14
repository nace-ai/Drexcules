"""The order of scheduled tools alone is insufficient evidence of a before and after check."""

import csv
import tempfile
import unittest
from pathlib import Path

from relay import COLUMNS, INSTRUCTION, Sequence, load, sequence, summary
from test_report import trial


def start(ident, name="bash", held=False):
    return {"type": "tool_start", "id": ident, "name": name, "held": held, "summary": "swe-exec 'python repro.py'"}


def end(ident, path=None):
    return {"type": "tool_done", "id": ident, "ok": path is not None, "change": {"path": path} if path else None}


class RelayTest(unittest.TestCase):
    def test_only_finished_calls_outside_the_edit_count(self):
        events = [
            {"type": "s2_start", "cue": INSTRUCTION},
            start(1),
            end(1),  # a nonzero exit can be evidence of a failure
            start(2),
            start(3, "edit"),
            end(2),
            start(4),
            end(3, "./module.py"),
            end(4),
            start(5),
            end(5),
            start(6, "write"),
            end(6, "helper.py"),
            start(7),
            end(7),
        ]
        self.assertEqual(sequence(events, ["module.py", "helper.py"]), Sequence(1, 2, 5, 1, 1))

    def test_unknown_order_and_held_requests_do_not_count(self):
        events = [
            start(1, held=True),
            end(1),
            start(2, "edit"),
            end(2, "tests/a.py"),
            start(3, "write"),
            end(3, "repro.py"),
            start(4),
            end(4),
            start(5),
        ]
        self.assertEqual(sequence(events, ["tests/a.py"]), Sequence(0, 0, 1, 0, 0))

    def test_require_one_consistent_measurement_per_attempt(self):
        t = trial("control", panel="before")
        row = [*t.key, 0, 1, 2, 1, 1]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "relay.csv"

            def read(*rows):
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows([COLUMNS, *rows])
                return load([t], path)

            self.assertEqual(summary([t], read(row)), [1, 0, 1, 1, 1, 1, 1])
            with self.assertRaisesRegex(ValueError, "Missing"):
                read()
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                read(row, row)
            for counts in ((0, 0, 2, 1, 0), (0, 1, 2, 2, 1), (1, 1, 2, 1, 1), (0, -1, 0, 0, 0)):
                with self.assertRaisesRegex(ValueError, "Inconsistent"):
                    read([*t.key, *counts])
