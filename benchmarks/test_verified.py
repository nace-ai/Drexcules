"""A local check or correct file location cannot substitute for passing the official grader."""

import unittest
from dataclasses import replace

from test_report import trial
from verified import Submission, audit, before_generation, category, file_ids


class TestVerified(unittest.TestCase):
    def setUp(self):
        self.row = Submission(
            trial(panel="swe-24", task="issue", model="sonnet", passed=0), file_ids("p1"), file_ids("p1 p3"), True, 1, 0
        )

    def test_only_explicit_controller_excerpts_before_generation_count(self):
        events = [
            {"type": "scout", "shown": [{"path": "./lib/a.py"}]},
            {"type": "look", "by": "s1", "shown": [{"path": "lib/b.py"}]},
            {"type": "look", "by": "s2", "shown": [{"path": "lib/c.py"}]},
            {"type": "search", "shown": [{"path": "lib/d.py"}]},
            {"type": "s2_start", "kind": "edit"},
            {"type": "look", "by": "s1", "shown": [{"path": "lib/e.py"}]},
        ]
        self.assertEqual(before_generation(events), {"lib/a.py", "lib/b.py"})

    def test_strict_subsets_are_distinct_from_alternative_fixes(self):
        row = self.row
        more = file_ids("p1 p2")
        self.assertEqual(category(row, [more]), "subset")
        self.assertEqual(category(row, [more, file_ids("p2")]), "different")
        self.assertEqual(category(row, [more, row.changed]), "same")
        self.assertEqual(category(row, []), "unresolved")
        self.assertEqual(category(replace(row, changed=frozenset()), []), "empty")

    def test_scope_excludes_other_models_and_issues(self):
        good = replace(self.row, trial=replace(self.row.trial, model="ds", passed=1), unfixed=0)
        other = replace(good, trial=replace(good.trial, task="different", model="sonnet"))
        text = "\n".join(audit([self.row, good, other]))
        self.assertIn("| Sonnet | Callosum | 1 | 0 | 1 | 0 | 0 | 0 |", text)
        self.assertIn("| Sonnet | Callosum | 2 | 2 | 2 | 1 |", text)

    def test_sensitivity_keeps_official_pass_and_all_costs(self):
        from verified import test_path

        for path in ["tests/data/a", "m/tests/helpers.py", "test_thing.py", "a/x_test.py", "tests.py", "a/conftest.py"]:
            self.assertTrue(test_path(path))
        for path in ["lib/django/test/client.py", "lib/contest.py", "test_utils.rs", "tests.txt", "app/latest.py"]:
            self.assertFalse(test_path(path))
        good = replace(self.row, trial=replace(self.row.trial, passed=1), unfixed=0)
        other = replace(good, tests=good.changed)
        text = "\n".join(audit([good, other, self.row]))
        self.assertIn("| Sonnet | Callosum | 3 | 1 | 1 | 2 | 1 |", text)
        with self.assertRaises(ValueError):
            replace(other, tests=file_ids("p2")).validate()

    def test_reject_invalid_paths_and_inconsistent_grades(self):
        for s in ("p0", "p1 p1", "lib/main.py"):
            with self.assertRaises(ValueError):
                file_ids(s)
        for row in [
            replace(self.row, trial=replace(self.row.trial, passed=1)),
            replace(self.row, trial=replace(self.row.trial, arm="pi")),
            replace(self.row, changed=frozenset()),
        ]:
            with self.assertRaises(ValueError):
                row.validate()
