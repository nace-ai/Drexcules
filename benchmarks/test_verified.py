"""A local check or correct file location cannot substitute for passing the official grader."""

import csv
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import constraints
from test_report import trial
from verified import Submission, audit, before_generation, category, file_ids, regrades


class TestVerified(unittest.TestCase):
    def setUp(self):
        self.row = Submission(
            trial(panel="swe-24", task="issue", model="sonnet", passed=0), file_ids("p1"), file_ids("p1 p3"), True, 1, 0
        )

    def test_regrade_matches_the_same_attempt_once_without_assuming_unique_patches(self):
        header = "source,panel,task,model,arm,rep,passed,bytes,patch_sha256"
        first = "trials,swe-24,issue,sonnet,current,1,0,100," + "a" * 64
        second = first.replace(",1,0,", ",2,0,")
        ledgers = {"trials": [self.row.trial, replace(self.row.trial, rep=2)]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.csv"
            path.write_text("\n".join([header, first, second]))
            self.assertEqual(regrades(path, ledgers), {"trials": 2})
            for invalid in (
                first,
                second[:-1],
                second.replace("trials", "followup"),
                second.replace(",0,", ",1,"),
                second.replace(",100,", ",0,"),
            ):
                path.write_text("\n".join([header, first, invalid]))
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    regrades(path, ledgers)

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

    def test_reference_overlap_is_on_old_lines_and_excludes_surrounding_context(self):
        from verified import overlap, reference_lines

        lines = reference_lines("""diff --git a/lib/a.py b/lib/a.py
--- a/lib/a.py
+++ b/lib/a.py
@@ -12,4 +12,3 @@
 context
-first
-second
+new
 last
@@ -33,2 +32,3 @@
 above
+added
 below
diff --git a/lib/new.py b/lib/new.py
--- /dev/null
+++ b/lib/new.py
@@ -0,0 +1 @@
+cannot be read yet
diff --git a/lib/b.py b/lib/b.py
--- a/lib/b.py
+++ b/lib/b.py
@@ -2,0 +3 @@
+insert
""")
        self.assertEqual(lines, {"lib/a.py": {13, 14, 33, 34}, "lib/b.py": {2, 3}})
        self.assertFalse(overlap([{"path": "lib/a.py", "start": 15, "end": 32}], lines))
        self.assertFalse(overlap([{"path": "lib/b.py", "start": 12, "end": 34}], lines))
        self.assertTrue(overlap([{"path": "./lib/a.py", "start": 14, "end": 16}], lines))
        self.assertTrue(overlap([{"path": "lib/a.py", "start": 21, "end": 33}], lines))
        self.assertFalse(overlap([], lines))

    def test_bridge_calls_use_both_time_units_and_ignore_unrelated_tools(self):
        from verified import bridge_times

        start = {"type": "tool_start", "name": "bash", "summary": "cd main && swe-exec 'pytest -q'"}
        finish = {"type": "tool_done", "elapsed": 1.5}
        self.assertEqual(
            bridge_times(
                [
                    {**start, "id": 1, "held": True},
                    {**start, "id": 2, "name": "edit"},
                    {**start, "id": 3, "summary": "other-swe-exec list"},
                    {**start, "id": 4},
                    {**start, "id": 5},
                    {**start, "id": 6},
                    {**finish, "id": 5, "ok": False, "elapsed": 2.75},
                    *[{**finish, "id": i, "elapsed": 99} for i in (1, 2, 3, 5)],
                    {**finish, "id": 4},
                ],
                pi=False,
            ),
            (2, 2.75, 0, 2.75, 4.25),
        )
        pi = [
            {"type": "tool_execution_start", "toolCallId": "a", "toolName": "bash", "args": {"command": "swe-exec ls"}},
            {"type": "tool_execution_end", "toolCallId": "a", "durationMs": 2500},
        ]
        self.assertEqual(bridge_times(pi, pi=True), (1, 2.5, 0, 2.5, 2.5))
        self.assertEqual(bridge_times(pi[:1], pi=True), (0, 0.0, 0, 0.0, 0.0))
        with self.assertRaises(ValueError):
            bridge_times([pi[0], {**pi[1], "durationMs": -1}], pi=True)

    def test_bridge_time_uses_largest_disjoint_chain(self):
        from verified import bridge_times

        def start(n):
            return {
                "type": "tool_start",
                "id": n,
                "name": "bash",
                "summary": "swe-exec run",
                "owner": "check" if n == 3 else None,
            }

        def end(n, seconds):
            return {"type": "tool_done", "id": n, "elapsed": seconds}

        # A and C have disjoint lifetimes but B may overlap both. Include D in either chain.
        events = [start(1), start(2), end(1, 4), start(3), end(2, 6), end(3, 4), start(4), end(4, 2)]
        self.assertEqual(bridge_times(events, pi=False), (4, 6, 1, 10, 16))
        events[4] = end(2, 9)
        self.assertEqual(bridge_times(events, pi=False), (4, 9, 1, 11, 19))
        with self.assertRaises(ValueError):
            bridge_times([start(1), start(1)], pi=False)

    def test_bridge_time_bounds_are_consistent(self):
        row = replace(self.row, bridge_calls=2, longest_bridge_s=0.4, disjoint_bridge_s=0.6, sum_bridge_s=0.8)
        row.validate()
        for changes in (
            dict(bridge_checks=3),
            dict(disjoint_bridge_s=0.3),
            dict(sum_bridge_s=0.5),
            dict(sum_bridge_s=0.9),
            dict(sum_bridge_s=float("nan")),
            dict(trial=replace(row.trial, arm="pi"), bridge_checks=1),
        ):
            with self.assertRaises(ValueError):
                replace(row, **changes).validate()

    def test_shell_durations_fit_inside_the_attempt(self):
        for calls, peak in [(-1, 0), (0, 1), (1, float("nan")), (2, self.row.trial.seconds + 1)]:
            with self.assertRaisesRegex(ValueError, "Inconsistent shell"):
                replace(self.row, bridge_calls=calls, longest_bridge_s=peak).validate()

    def test_unseen_reference_cannot_count_as_an_initial_hit(self):
        match = replace(self.row, reference=file_ids("p3"), hit=True)
        match.validate()
        with self.assertRaises(ValueError):
            replace(match, reference=file_ids("p2")).validate()
        text = "\n".join(audit([match]))
        self.assertIn("| Sonnet | Frozen | 1 | 1 | 1 | 0 | 1 | 0 | 0 |", text)

    def test_disagreements_preserve_repetitions_and_diagnose_only_control_wins(self):
        from verified import disagreements

        rows = []
        for arm, passed in (("revised", [1, 0, 0, 1]), ("pi", [0, 1, 0, 1]), ("baseline", [1, 0, 0, 1])):
            for rep, ok in enumerate(passed, 1):
                attempt = replace(self.row.trial, arm=arm, passed=ok, rep=rep, receipts=int(arm == "revised"))
                row = replace(
                    self.row,
                    trial=attempt,
                    unfixed=1 - ok,
                    reference=file_ids("p1 p3"),
                    opened=self.row.opened if arm != "pi" else frozenset(),
                    hit=rep == 2 and arm != "pi",
                )
                row.validate()
                rows.append(row)
        self.assertEqual(
            [row[2:] for row in disagreements(rows[::-1])],
            [["pi", 1, 1, 1, 1, 1, 1, 1], ["Previous", 2, 0, 0, 2, 0, 0, 0]],
        )
        with self.assertRaisesRegex(ValueError, "Missing baseline"):
            list(disagreements(rows[:-1]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            list(disagreements([*rows, rows[0]]))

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
        self.assertIn("| Sonnet | Frozen | 1 | 0 | 1 | 0 | 0 | 0 |", text)
        self.assertIn("| Sonnet | Frozen | 2 | 2 | 2 | 1 |", text)

    def test_sensitivity_keeps_official_pass_and_all_costs(self):
        from verified import test_path

        for path in ["tests/data/a", "m/tests/helpers.py", "test_thing.py", "a/x_test.py", "tests.py", "a/conftest.py"]:
            self.assertTrue(test_path(path))
        for path in ["lib/django/test/client.py", "lib/contest.py", "test_utils.rs", "tests.txt", "app/latest.py"]:
            self.assertFalse(test_path(path))
        good = replace(self.row, trial=replace(self.row.trial, passed=1, rep=2), unfixed=0)
        other = replace(good, trial=replace(good.trial, rep=3), tests=good.changed)
        text = "\n".join(audit([good, other, self.row]))
        self.assertIn("| Sonnet | Frozen | 3 | 1 | 1 | 2 | 1 |", text)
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


class TestConstraintStudy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "scope.csv"
        self.trials = [
            trial(arm, panel=panel, task=task, model=model, rep=rep)
            for panel, task, model, arm, rep in constraints.design()
        ]
        self.evidence = [[r.task, r.arm, r.rep, int(r.rep == 1), 0, 0, 0] for r in self.trials]

    def load(self):
        with self.path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(constraints.COLUMNS)
            writer.writerows(reversed(self.evidence))
        return constraints.join(self.trials, self.path)

    def test_scope_and_efficiency_include_all_charges(self):
        self.assertEqual(list(constraints.NAMES), list(constraints.PLAN["builds"]))
        self.assertEqual(len(self.trials), 56)
        report = "\n".join(constraints.render(self.load()))
        self.assertIn("| Sonnet | Control | 12/12 | 6 | 3.33 | 1.67 |", report)
        self.assertIn("| DeepSeek | + Edit guard | 2/2 | 1 | 3.33 | 1.67 |", report)

    def test_missing_duplicate_and_impossible_events(self):
        row = self.evidence.pop()
        with self.assertRaisesRegex(ValueError, "Missing evidence"):
            self.load()
        self.evidence.extend([row, row])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load()
        self.evidence.pop()
        self.evidence[0][5] = 1
        with self.assertRaisesRegex(ValueError, "Impossible"):
            self.load()

    def test_missing_attempt(self):
        self.trials.pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.load()
