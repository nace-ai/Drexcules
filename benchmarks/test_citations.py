"""A trial gets one score regardless of how many explanations it generated."""

import csv
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from citations import COLUMNS, Evidence, design, join, summaries
from test_report import trial


class TestCitations(unittest.TestCase):
    def test_all_questions_and_extra_trials_are_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.csv"
            attempts = []
            with path.open("w") as f:
                writer = csv.writer(f)
                writer.writerow(COLUMNS)
                for p, task, model, arm, rep in design():
                    t = trial(arm, panel=p, task=task, model=model, rep=rep)
                    attempts.append(t)
                    writer.writerow([*t.key, int(arm != "control"), 0, 1, 1, 0])
            data = join(attempts, path)
            self.assertEqual(len(data), 198)
            rows = list(summaries(data))
            self.assertEqual([r[3] for r in rows], ["23/23"] * 6 + ["10/10"] * 6)
            with self.assertRaises(ValueError):
                join(attempts[:-1], path)
            attempts[0] = replace(attempts[0], missing=1)
            with self.assertRaises(ValueError):
                join(attempts, path)

    def test_initial_answer_cannot_change_a_score_without_another_answer(self):
        obs = Evidence(trial("control", s2_requests=2), 0, 0, 2, 0, 1)
        obs.validate()
        for values in [dict(answers=1), dict(helpers=1), dict(cues=1), dict(first_passed=-1)]:
            with self.assertRaises(ValueError):
                replace(obs, **values).validate()
