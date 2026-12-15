"""Verify the published standalone measurements without API keys, fixtures or a Drexon install."""

import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from statistics import median

from results import HERE, PANELS


class Measurements(unittest.TestCase):
    def test_timeout_client_checks_match_the_original_grades_and_attempts(self):
        fields = ("arm", "model", "rep")

        def key(ledger, row):
            return (ledger, *(row[f] for f in fields))

        scored = {}
        for ledger in ("trials", "followup", "synchronized"):
            with (HERE / f"{ledger}.csv").open() as source:
                for row in csv.DictReader(source):
                    if row["panel"] == "code" and row["task"] == "add_flag":
                        scored[key(ledger, row)] = row["passed"]
        self.assertEqual(len(scored), 36)
        failures = {
            ("trials", "current", "ds", "3"): ("TypeError",) * 3,
            ("synchronized", "current", "ds", "1"): ("6.0",) * 3,
        }
        with (HERE / "timeout-check.csv").open() as source:
            for row in csv.DictReader(source):
                attempt = key(row["ledger"], row)
                self.assertEqual(row["passed"], scored.pop(attempt))
                self.assertEqual(
                    (row["default"], row["integer"], row["fractional"]),
                    failures.get(attempt, ("6.0", "3.0", "2.5")),
                )
                for field in ("cli_sha256", "client_sha256"):
                    self.assertRegex(row[field], r"^[a-f0-9]{64}$")
        self.assertFalse(scored)

    def test_guard_probes(self):
        from guard_probe import report

        out = io.StringIO()
        with redirect_stdout(out):
            report(HERE / "guard.csv")
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "prior 17/23 correct, 6 missed holds, 0 extra holds, 14140 in, 2125 out, 18 requests, 6279 ms",
                "focus 23/23 correct, 0 missed holds, 0 extra holds, 11743 in, 2146 out, 18 requests, 6301 ms",
                "state 23/23 correct, 0 missed holds, 0 extra holds, 12026 in, 2142 out, 18 requests, 5773 ms",
                "label 23/23 correct, 0 missed holds, 0 extra holds, 12180 in, 2144 out, 18 requests, 5946 ms",
            ],
        )

    def test_ranking_reuses_one_fingerprint_without_changing_the_candidates(self):
        with (HERE / "related.csv").open() as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 30)
        for name, hits, checks, old, new in [
            ("base.py", 354, 598, 135.9, 9.5),
            ("test_models.py", 522, 661, 139.4, 9.2),
            ("test_operations.py", 544, 779, 299.4, 20.5),
        ]:
            group = [r for r in rows if Path(r["path"]).name == name]
            self.assertEqual([int(r["order"]) for r in group], list(range(1, 11)))
            self.assertEqual({int(r["hits"]) for r in group}, {hits})
            self.assertEqual({int(r["selected"]) for r in group}, {6})
            self.assertEqual(len({r["sha256"] for r in group}), 1)
            self.assertRegex(group[0]["sha256"], r"^[a-f0-9]{64}$")
            for arm, count, millis in [("before", checks, old), ("after", 1, new)]:
                subset = [r for r in group if r["arm"] == arm]
                self.assertEqual(len(subset), 5)
                self.assertEqual({int(r["checks"]) for r in subset}, {count})
                self.assertEqual(round(median(float(r["seconds"]) * 1000 for r in subset), 1), millis)

    def test_optional_tree_measurements(self):
        self.check_tree("tree.csv", [("current", 8.24, 1.92), ("baseline", 7.99, 1.83)])
        self.check_tree("tree-revised.csv", [("revised", 6.91, 1.7), ("baseline", 6.9, 1.67)])

    def check_tree(self, name, expected):
        with (HERE / name).open() as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 12)
        sequence = [expected[i][0] for i in (0, 1, 1, 0, 0, 1)]
        self.assertEqual(
            [(int(row["order"]), row["arm"], row["stage"]) for row in rows],
            [(i, arm, stage) for i, arm in enumerate(sequence, 1) for stage in ("first", "unchanged")],
        )
        for arm, first, rebuild in expected:
            for stage, elapsed in [("first", first), ("unchanged", rebuild)]:
                times = [float(row["full_s"]) for row in rows if row["arm"] == arm and row["stage"] == stage]
                self.assertEqual(len(times), 3)
                self.assertEqual(round(median(times), 2), elapsed)
        for row in rows:
            fields = ("files", "chunks", "passages", "json_bytes", "sqlite_bytes")
            self.assertEqual([int(row[k]) for k in fields], [4588, 40972, 42490, 98856982, 24485888])
            self.assertAlmostEqual(float(row["full_s"]), float(row["index_s"]) + float(row["lexical_s"]), delta=0.00011)

    def test_index_timings(self):
        for file, arm, hashes, times in [
            ("index-revised.csv", "revised", 2, ((3.6, 118.185), (7.3, 211.218))),
            ("index.csv", "current", 2, ((4.5, 131.939), (8.6, 232.286))),
            ("index-candidate.csv", "candidate", 1, ((3.7, 117.445), (8.6, 228.830))),
        ]:
            with self.subTest(file=file), (HERE / file).open() as source:
                runs = list(csv.DictReader(source))
                a, b = arm, "baseline"
                self.assertEqual([r["arm"] for r in runs], [a, b, b, a, a, b])
                self.assertEqual([int(r["order"]) for r in runs], list(range(1, 7)))
                self.assertEqual(len({r["sha256"] for r in runs}), hashes)
                for r in runs:
                    self.assertRegex(r["sha256"], r"^[a-f0-9]{64}$")
                    self.assertEqual(
                        [int(r[k]) for k in ("first", "indexed", "failed", "passages")], [866, 866, 1, 17646]
                    )
                    self.assertTrue(0 < float(r["first_s"]) < float(r["full_s"]))
                for name, (first, full) in zip((a, b), times, strict=True):
                    sample = [r for r in runs if r["arm"] == name]
                    self.assertEqual(len({r["sha256"] for r in sample}), 1)
                    self.assertEqual(median(float(r["first_s"]) for r in sample), first)
                    self.assertEqual(median(float(r["full_s"]) for r in sample), full)
        with (HERE / "index.csv").open() as earlier, (HERE / "index-revised.csv").open() as current:
            self.assertEqual(
                [r["sha256"] for r in csv.DictReader(earlier)], [r["sha256"] for r in csv.DictReader(current)]
            )
        with (HERE / "index-deltas.csv").open() as source:
            changes = list(csv.DictReader(source))
        self.assertEqual(len({(r["paper"], r["page"]) for r in changes}), 12)
        self.assertEqual(len({r["paper"] for r in changes}), 2)
        self.assertTrue(all(r["changed_title"] == "0" and r["before_sha256"] != r["after_sha256"] for r in changes))
        self.assertEqual([sum(int(r[f"{key}_chars"]) for r in changes) for key in ("before", "after")], [45667, 48699])


class TestSearch(unittest.TestCase):
    def test_development_search_cases(self):
        from time_search import CASES, summary

        tasks = {c["task"] for c in CASES}
        self.assertEqual(len(tasks), len(CASES))
        self.assertLessEqual(tasks, set((HERE / "excluded.txt").read_text().split()))
        for spec in PANELS.values():
            self.assertTrue(tasks.isdisjoint(spec["tasks"]))
        out = io.StringIO()
        with redirect_stdout(out):
            summary(HERE / "search.csv")
        self.assertEqual(out.getvalue().count("18/27 first · 27 listed"), 4)
        self.assertIn("27/27 identical ordered lists", out.getvalue())

    def test_separate_term_selection_from_completed_tasks(self):
        from term_rank import summary

        ranks = HERE / "term-rank.csv"
        self.assertEqual(
            list(summary(ranks)),
            [
                ["substring", 20, 17, 3, 13, 14],
                ["quoted", 20, 15, 3, 13, 14],
                ["named", 20, 18, 3, 15, 15],
                ["combined", 20, 16, 3, 15, 15],
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp) / ranks.name
            partial.write_text("\n".join(ranks.read_text().splitlines()[:-1]))
            with self.assertRaisesRegex(ValueError, "Unmatched"):
                list(summary(partial))

    def test_latest_search(self):
        from time_search import summary

        out = io.StringIO()
        with redirect_stdout(out):
            summary(HERE / "search-revised.csv")
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "rg before · 0.334s median · 3 processes · 18/27 first · 27 listed",
                "rg after · 0.285s median · 3 processes · 19/27 first · 27 listed",
                "18/27 identical ordered lists",
                "fallback before · 5.291s median · 27 processes · 18/27 first · 27 listed",
                "fallback after · 0.459s median · 2 processes · 19/27 first · 27 listed",
                "0/27 identical ordered lists",
            ],
        )

    def test_duplicate_and_invalid_rows(self):
        from time_search import summary

        lines = (HERE / "search.csv").read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "search.csv"
            path.write_text("\n".join([*lines[:-1], lines[1]]))
            with self.assertRaisesRegex(ValueError, "mismatched"):
                summary(path)
            cells = lines[1].split(",")
            cells[3] = "nan"
            lines[1] = ",".join(cells)
            path.write_text("\n".join(lines))
            with self.assertRaisesRegex(ValueError, "Invalid measurement"):
                summary(path)


if __name__ == "__main__":
    unittest.main()
