"""Test accounting and pairing without access to the models or fixtures."""

import csv
import hashlib
import tempfile
import unittest
from dataclasses import asdict, fields, replace
from pathlib import Path

from report import SUITES, interactions, paired, score
from results import HERE, PANELS, PLAN, Trial, expected, read


def trial(arm="current", **values):
    defaults = {f.name: 0 for f in fields(Trial)}
    defaults.update(
        panel="code",
        task="status",
        model="ds",
        arm=arm,
        rep=1,
        passed=1,
        seconds=2.0,
        s2_requests=1,
        s2_input=1_000_000,
        s2_usd=0.3,
    )
    return Trial(**(defaults | values))


class TestAccounting(unittest.TestCase):
    def test_cost_and_failures(self):
        t = trial(s1_input=1_000_000, s1_output=100_000, s1_requests=2, s1_questions=5, s2_usd=0.06)
        self.assertAlmostEqual(t.usd, 0.1)
        self.assertAlmostEqual(t.fixed_usd, 0.34)
        self.assertAlmostEqual(t.legacy_usd, 0.12)
        fail = replace(t, rep=2, passed=0, timeout=1, s2_usd=0.36, seconds=8)
        self.assertEqual(score([t, fail]), ["1/2", "2.00", "0.25000", "5.0", "5.0"])

    def test_cache_is_inside_input(self):
        t = trial(
            model="sonnet",
            s2_input=3_000_000,
            cache_read=1_000_000,
            cache_write=1_000_000,
            s2_output=100_000,
            s2_usd=5.60,
        )
        t.validate()
        self.assertAlmostEqual(t.fixed_usd, 5.60)
        with self.assertRaisesRegex(ValueError, "cached tokens"):
            replace(t, s2_input=1_000_000).validate()

    def test_forbid_invalid_and_nonfinite_measures(self):
        for t in (
            trial("pi", s1_requests=1),
            trial("pi", watch_s=1.2),
            trial(first_confident=1),
            trial(seconds=float("nan")),
            trial(passed=3),
            trial(rate_limited=3),
            trial(s2_usd=-0.01),
            trial(s2_requests=0),
            trial(tests_fraction=1.1),
        ):
            with self.subTest(t=t), self.assertRaises(ValueError):
                t.validate()

    def test_interaction_excludes_missed_answer_from_time_only(self):
        results = list(interactions([trial(answer_s=0.4), trial(rep=2, passed=0, answer_s=10.1)]))
        self.assertEqual(results[0][-3:], ["1/2", 1, "0.40"])


class TestDesign(unittest.TestCase):
    def test_fixed_panel_and_additional_sample(self):
        rows = list(expected())
        from collections import Counter

        from results import TERMINAL, comparable, planned

        self.assertEqual(len(list(planned())), 3200)
        self.assertEqual(len(rows), 3100)
        self.assertEqual(set(TERMINAL), {task for panel, task, *_ in planned() if panel.startswith("tb-")})
        terminal = [trial(a, panel=p, task=t, model=m, rep=r) for p, t, m, a, r in rows if p.startswith("tb-")]
        self.assertEqual(Counter(t.arm for t in terminal), {"baseline": 28, "pi": 28, "candidate": 26, "current": 10})
        kept = comparable(terminal)
        self.assertEqual(len(kept), 40)
        self.assertEqual({t.task for t in kept}, {"fin-saccr-rwa", "glycan-ms2-elucidation", "roy-polymorph-cn"})
        self.assertEqual({t.key for t in kept}, {t.key for t in comparable(replace(t, passed=0) for t in terminal)})
        self.assertEqual(len(set(rows)), len(rows))
        self.assertCountEqual(PANELS, [p for subset in SUITES.values() for p in subset])
        excluded = set((HERE / "excluded.txt").read_text().splitlines())
        self.assertEqual(len(excluded), 133)
        for panel in ("swe-24", "swe-12", "swe-light"):
            self.assertTrue(set(PANELS[panel]["tasks"]) <= excluded)
        tasks = PANELS["swe-extra"]["tasks"]
        self.assertTrue(excluded.isdisjoint(tasks))
        prefix = PLAN["selection_prefix"]
        self.assertEqual(tasks, sorted(tasks, key=lambda task: hashlib.sha256((prefix + task).encode()).digest()))

    def test_unmatched_terminal_attempts_still_enter_the_ledger(self):
        from terminal import report, stopped

        rows = [trial(a, panel=p, task=t, model=m, rep=r) for p, t, m, a, r in expected() if p.startswith("tb-")]
        aborted = stopped(HERE / "interrupted.csv")
        doc = "\n".join(report(rows, aborted))
        self.assertIn("Matched | 40 |", doc)
        self.assertIn("Unmatched | 52 |", doc)
        self.assertIn("`cad-model` | No | — | 2/2 | 2/2 | —", doc)
        with self.assertRaisesRegex(ValueError, "cutoff"):
            list(report(rows[:-1], aborted))

    def test_each_verified_round_contains_the_same_36_issues(self):
        from breakdown import verified_rounds

        rows = [trial(arm, panel=p, task=t, rep=r, model=m) for p, t, m, arm, r in expected()]
        first, second = verified_rounds(rows)
        self.assertEqual(len(first), 48 * 4)
        self.assertEqual(len(second), len(first))
        self.assertTrue({t.key for t in first}.isdisjoint(t.key for t in second))
        for batch in (first, second):
            self.assertEqual(len({t.task for t in batch}), 36)
            self.assertEqual(sum(t.panel == "swe-12" for t in batch), 24 * 4)

    def test_pairs_keep_repeats_together(self):
        rows = [
            trial(s2_usd=0.5),
            trial("pi", seconds=4, s2_usd=1),
            trial(rep=2, passed=0, s2_usd=0.5),
            trial("pi", rep=2, seconds=4, s2_usd=1),
        ]
        out = paired(rows, "pi", draws=200)
        self.assertEqual(out[0], "-50.0 [-50.0, -50.0]")
        self.assertEqual(out[1], "+0.0 [+0.0, +0.0]")
        self.assertEqual(out[2:], ["-50.0 [-50.0, -50.0]"] * 2)
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            paired(rows[1:], "pi")
        with self.assertRaisesRegex(ValueError, "one model"):
            paired([*rows, trial(model="sonnet")], "pi")

    def test_reject_duplicates_and_missing_rows(self):
        record = asdict(trial())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.csv"
            with path.open("w") as f:
                writer = csv.DictWriter(f, list(record))
                writer.writeheader()
                writer.writerow(record)
            self.assertEqual(read(path, check_plan=False), [trial()])
            with self.assertRaisesRegex(ValueError, "Missing attempt"):
                read(path)
            with path.open("a") as f:
                csv.DictWriter(f, list(record)).writerow(record)
            with self.assertRaisesRegex(ValueError, "Duplicate attempt"):
                read(path, check_plan=False)


class TestSupplement(unittest.TestCase):
    def test_matches_previous_walk_on_repetition(self):
        from breakdown import matched_by_route
        from report import LABEL

        rows = [
            trial(
                arm,
                rep=rep,
                walks=int((arm == "baseline" and rep == 2) or (arm == "current" and rep == 1)),
                seconds=rep * 10,
            )
            for arm in ("current", "baseline", "pi", "candidate")
            for rep in (1, 2)
        ]
        cut = list(matched_by_route(rows, "test", ("code",), [("Walk", lambda t: t.walks)], LABEL))
        self.assertEqual([r[6] for r in cut], ["20.0"] * 4)
        self.assertEqual([r[4] for r in cut], ["1/1"] * 4)

    def test_per_pass_means_then_sums(self):
        from breakdown import per_pass

        rows = [trial(rep=1, seconds=8), trial(rep=2, seconds=12), trial(task="steer", seconds=5)]
        self.assertEqual(per_pass(rows, "test"), ["test", "3/3", "0.6000", "0.0000", "15.0", "0.0", "2.0"])

    def test_command_signals_require_paired_results(self):
        from signals import control

        command = {"command": "python -m pip download something"}
        stream = [
            {"type": "s2_done", "calls": [{"id": "b", "name": "bash", "arguments": command}]},
            {"type": "tool_done", "id": "other", "content": "connection refused"},
            {"type": "tool_done", "id": "b", "content": "local cache"},
        ]
        result = control(stream, pi=False)
        self.assertEqual((result["fetch_markers"], result["connect_errors"]), (1, 0))
        stream[-1]["content"] = "could not resolve host"
        self.assertEqual(control(stream, False)["connect_errors"], 1)
        log = [
            {"type": "tool_execution_start", "toolCallId": "b", "toolName": "bash", "args": command},
            {"type": "tool_execution_end", "toolCallId": "b", "result": {"content": [{"text": "Connection refused"}]}},
        ]
        entry = control(log, pi=True)
        self.assertEqual((entry["fetch_markers"], entry["connect_errors"]), (1, 1))
        self.assertEqual(control([log[0] | {"toolName": "write"}], True)["fetch_markers"], 0)

    def test_pi_background_requests_count_inside_http_attempts(self):
        from signals import control

        event = {"type": "entry_appended", "entry": {"type": "usage", "kind": "cache_warm"}}
        log = [event, {"type": "message_start"}, event, {"type": "entry_appended", "entry": {}}]
        fields = control(log, pi=True)
        self.assertEqual(fields["pi_cache_warm"], 2)
        trial("pi", **fields, s2_requests=3).validate()
        with self.assertRaisesRegex(ValueError, "cache warm"):
            trial("pi", **fields).validate()
        with self.assertRaisesRegex(ValueError, "cache warm"):
            trial("baseline", **fields, s2_requests=3).validate()

    def test_reject_unattributed_batches_and_pi_controller(self):
        with self.assertRaisesRegex(ValueError, "batch"):
            trial(s1_requests=1, s1_questions=0).validate()
        with self.assertRaisesRegex(ValueError, "System 1"):
            trial("pi", confident=1).validate()

    def test_all_panels_render(self):
        from unittest.mock import patch

        import report

        attempts = [
            trial(arm, panel=panel, task=task, rep=rep, model=model) for panel, task, model, arm, rep in expected()
        ]
        compare = report.paired
        with patch.object(report, "paired", side_effect=lambda rows, arm: compare(rows, arm, draws=10)):
            document = "\n".join(report.report(attempts))
        for name in SUITES:
            self.assertIn("| " + name + " |", document)
        self.assertIn("Without interruptions or hang | Sonnet | Drexon | 30/30", document)
        self.assertIn("Verified, original 36 | Sonnet | Previous | 96/96", document)
        self.assertIn("No rating | Drexon | 96/96", document)
        self.assertIn("Verified round 2 | Sonnet | pi", document)
        self.assertNotIn("None", document)


class TestExperiments(unittest.TestCase):
    @staticmethod
    def records():
        from experiments import design

        def make(key):
            panel, task, model, arm, rep = key
            return trial(arm, panel=panel, task=task, model=model, rep=rep)

        return [make(k) for k in design()]

    def test_match_on_all_dimensions(self):
        from experiments import assemble, design

        extras = self.records()
        plan = list(design())
        self.assertEqual(len(plan), 1170)
        self.assertEqual(sum(k[0] == "diff_review" for k in plan), 32)
        self.assertIn(("diff_review", "matplotlib__matplotlib-24177", "sonnet", "review", 4), plan)
        self.assertIn(("diff_review", "django__django-15916", "sonnet", "revised", 4), plan)
        self.assertEqual(
            {key for key in plan if key[0] == "finish"},
            {
                ("finish", task, model, setting, rep)
                for task in PANELS["swe-light"]["tasks"]
                for model in ("ds", "sonnet")
                for setting in ("revised", "early")
                for rep in (1, 2)
            },
        )
        self.assertEqual(sum(key[0] == "terms" for key in plan), 52)
        self.assertEqual(sum(key[0] == "terms_light" for key in plan), 56)
        self.assertTrue({key[1] for key in plan if key[0] == "terms_light"} <= set(PANELS["swe-light"]["tasks"]))
        self.assertEqual(sum(key[0] == "before_edges" for key in plan), 64)
        self.assertIn(("before_edges", "sympy__sympy-13798", "ds", "compare", 2), plan)
        self.assertEqual(sum(key[0] == "notes" for key in plan), 184)
        self.assertEqual(sum(key[0] == "note_queries" for key in plan), 24)
        self.assertIn(("before", "matplotlib__matplotlib-24177", "sonnet", "compare", 2), plan)
        self.assertIn(("before_repeat", "matplotlib__matplotlib-24177", "sonnet", "control", 3), plan)
        self.assertNotIn(("before", "matplotlib__matplotlib-24177", "sonnet", "compare", 3), plan)
        self.assertIn(("stop", "session-window-debug", "ds", "candidate_next", 2), plan)
        self.assertNotIn(("stop", "session-window-debug", "ds", "current", 2), plan)
        self.assertIn(("stop_controls", "session-window-debug", "ds", "candidate", 3), plan)
        self.assertIn(("light", PANELS["swe-light"]["tasks"][0], "ds", "current", 1), plan)
        rows = assemble(reversed(extras))
        self.assertEqual([r.key for r in rows], plan)

    def test_extra_data_cannot_replace_missing_controls(self):
        from experiments import assemble

        extras = self.records()
        with self.assertRaisesRegex(ValueError, "Missing additional"):
            assemble(extras[1:])
        with self.assertRaisesRegex(ValueError, "Duplicate additional"):
            assemble([*extras, extras[1]])
        with self.assertRaisesRegex(ValueError, "Unexpected additional"):
            assemble([*extras, trial()])

    def test_walk_split_is_paired_within_the_same_revision(self):
        from experiments import walk_pairs

        rows = [
            trial("walk", s1_requests=77, walks=1, passed=0),
            trial("candidate_walk", s1_requests=8),
            trial("candidate", passed=0),
            trial("current", s1_requests=7),
        ]
        groups = list(walk_pairs(rows))
        self.assertEqual(groups[0][:5], ["Frozen", "Yes", "1/1", 1, 7])
        self.assertEqual(groups[1][:5], ["With walk", "Yes", "0/1", 0, 77])
        self.assertEqual(groups[2][:4], ["Candidate", "No", "0/1", 0])
        self.assertEqual(groups[3][:4], ["Candidate with walk", "No", "1/1", 1])
        with self.assertRaises(ValueError):
            list(walk_pairs(rows[1:]))

    def test_supplementary_tables(self):
        from unittest.mock import patch

        from experiments import assemble, render

        with patch("experiments.paired", side_effect=lambda r, a, **kw: paired(r, a, draws=50, **kw)):
            text = "\n".join(render(assemble(self.records())))
        self.assertEqual(text.count("## "), 21)
        self.assertEqual(text.count("| Drexon | Review |"), 1)
        self.assertEqual(text.count("Stopping confidence replication"), 2)
        self.assertEqual(text.count("| Drexon | 0.5 |"), 2)
        self.assertEqual(text.count("Check an adjacent case"), 2)
        self.assertEqual(text.count("Passes/$ Δ"), 20)
        self.assertIn("Two more attempts on the Matplotlib regression", text)
        self.assertIn("With walk", text)
        self.assertIn("`--done-sure 1.01`", text)
        self.assertIn("45/45", text)


class TestPilots(unittest.TestCase):
    def records(self):
        from pilots import design

        return [
            trial(arm=arm, panel=panel, task=task, model=model, rep=rep, s2_usd=0.3 if model == "ds" else 2.0)
            for panel, task, model, arm, rep in design()
        ]

    def test_pilot_matrix_and_diagnostic_labels(self):
        from pilots import BUILDS, PILOTS, render, validate

        rows = self.records()
        self.assertEqual(len(rows), 1200)
        self.assertEqual({a for p in PILOTS.values() for a in p["arms"]}, BUILDS.keys())
        self.assertEqual(BUILDS["v3"], BUILDS["spelling"])
        self.assertNotEqual(BUILDS["v3"]["sha256"], BUILDS["exactcase"]["sha256"])
        self.assertEqual(validate(reversed(rows)), rows)
        text = "\n".join(render(rows))
        self.assertEqual(text.count("## "), len(PILOTS))
        self.assertEqual(text.count("Grading uncertain"), 3)
        self.assertIn("did not apply", text)
        self.assertIn("27/27", text)

    def test_fail_closed_on_partial_usage_or_panel(self):
        from pilots import validate

        rows = self.records()
        for msg, sample in (
            ("Missing pilot", rows[1:]),
            ("duplicate pilot", [*rows, rows[0]]),
            ("Missing usage", [replace(rows[0], missing=1), *rows[1:]]),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(ValueError, msg):
                validate(sample)


class TestSignals(unittest.TestCase):
    def test_pi_arguments_only_and_both_log_formats(self):
        from signals import control

        path = "/path/to/node_modules/@earendil-works/pi-coding-agent/README.md"
        for e in [
            {"type": "tool_start", "summary": f"cd {path}"},
            {"type": "tool_execution_start", "args": {"path": path}},
        ]:
            self.assertEqual(control([e, e], True)["pi_package"], 1)
        self.assertEqual(control([{"type": "tool_done", "content": path}], True)["pi_package"], 0)
        self.assertEqual(control([{"type": "tool_start", "summary": "cat node_modules/a/b"}], True)["pi_package"], 0)

    def test_count_edit_misses_and_match_only_the_next_request(self):
        from signals import control

        event = {"type": "forget", "prompt_tokens": 90001, "chars": 18320, "reasoning_steps": 3}
        after = {
            "type": "s2_done",
            "usage": {"input_tokens": 63800, "cache_read_tokens": 4358, "cache_write_tokens": 7000},
        }
        got = control(
            [
                {"type": "s2_start", "kind": "edit"},
                {"type": "decision", "name": "cue", "action": "off", "moment": "step 2: edit"},
                {"type": "decision", "name": "cue", "action": "off", "moment": "step 5: answer"},
                event,
                after,
                after,
                event,
            ],
            False,
        )
        self.assertEqual((got["off_edit"], got["edit_cues"], got["off_cue"]), (1, 1, 2))
        self.assertEqual((got["next_prompts"], got["compactions"]), (1, 2))
        self.assertEqual((got["before_input"], got["after_input"]), (90001, 63800))
        self.assertEqual((got["after_cached"], got["after_written"]), (4358, 7000))
        self.assertEqual((got["removed_chars"], got["removed_steps"]), (36640, 6))
        trial(**got).validate()
        for wrong in [{"off_edit": 2}, {"after_input": 0}, {"pi_package": 1}, {"compactions": 0}]:
            with self.assertRaises(ValueError):
                trial(**(got | wrong)).validate()


class TestLocations(unittest.TestCase):
    def test_reference_ranges_and_prompt_are_separate(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from locate import CASES, hits, prompt
        from source_report import PLAIN, VERIFIED

        self.assertEqual((len(PLAIN), len(VERIFIED)), (20, 40))
        self.assertEqual(VERIFIED & set(PANELS["swe-light"]["tasks"]), set(PANELS["swe-light"]["tasks"]))
        self.assertFalse(VERIFIED & set(PANELS["swe-extra"]["tasks"]))
        task = next(iter(VERIFIED))
        with patch(
            "locate.issue",
            return_value="Please fix.\n\n## Environment\nThe repository is checked out in your current folder.",
        ):
            self.assertEqual(prompt(task, CASES[task], Path("split.parquet")), "Please fix.")
        with self.assertRaises(ValueError):
            prompt(task, CASES[task], None)
        first = SimpleNamespace(path="a.py", start=1, end=5)
        last = SimpleNamespace(path="a.py", start=10, end=13)
        self.assertEqual(hits([first, last], [("a.py", 6, 10)]), (1, 0))
        self.assertEqual(hits([first, last], [("b.py", 1, 5)]), (0, 0))
        self.assertEqual(hits([first, last], [("a.py", 5, 9)]), (1, 1))

    def test_location_attempts_must_be_complete_and_rates_possible(self):
        from source_report import Location, design, summarize, validate

        rows = [
            Location(task, method, build, 1, 0, 0.95 if method != "walk" else None, 1, 0, 2, 0, 3, 1, 1, 12, 2000, 0)
            for task, method, build in design()
        ]
        self.assertEqual(len(rows), 496)
        self.assertEqual(sum(r.method == "initial" for r in rows), 144)
        self.assertEqual(sum(r.method == "walk" for r in rows), 64)
        self.assertEqual({r.build for r in rows if r.method == "initial"}, {"baseline", "revised"})
        text = "\n".join(summarize(rows))
        self.assertIn("32/32", text)
        self.assertIn("Orientation (3,000)", text)
        self.assertIn("Search (6,000)", text)
        for cases in [
            rows[1:],
            [*rows, rows[0]],
            [replace(rows[0], limited=2), *rows[1:]],
            [replace(rows[0], confidence=float("nan")), *rows[1:]],
        ]:
            with self.assertRaises(ValueError):
                validate(cases)


class TestTerminalDetails(unittest.TestCase):
    def test_long_tasks_are_selected_by_prior_task_id_and_model(self):
        from breakdown import terminal_slices
        from report import LABEL

        data = [
            trial(panel="tb-ext", task=task, model=model, tests_fraction=0.5, timeout=1)
            for task in ("music-harmony", "cad-model", "session-window-debug")
            for model in ("ds", "sonnet")
        ]
        rows = list(terminal_slices([*data, trial()], LABEL))
        self.assertEqual([r[3] for r in rows], [1, 2, 2, 1])
        self.assertEqual(rows[2][4:6], ["2/2", "0.500"])
        self.assertEqual(rows[2][-1], 2)

    def test_receipt_pairings_do_not_cross_repetitions_or_models(self):
        from breakdown import receipts
        from report import LABEL

        cases = [
            trial(
                arm,
                panel="tb-fast",
                task="fin-saccr-rwa",
                rep=rep,
                passed=int((rep == 1) == (arm == "pi")),
                receipts=int(arm == "current" and rep == 1),
                s2_requests=2 if arm == "current" else rep * 4,
            )
            for rep in [2, 1]
            for arm in ("current", "pi")
        ]
        self.assertEqual(
            list(receipts(cases, LABEL)),
            [
                ["DeepSeek", "Drexon", "Yes", 1, 0, 1, 0, 1, "0.50"],
                ["DeepSeek", "Drexon", "No", 1, 1, 0, 1, 0, "0.25"],
            ],
        )


class StartingEvidence(unittest.TestCase):
    def test_match_every_attempt_and_separate_repeat_variation_from_line_hits(self):
        from experiments import evidence, openings

        ordered = [
            (name, [trial(name, panel="terms", rep=i, passed=int(i == 2)) for i in (1, 2)])
            for name in ("substring", "callnames")
        ]
        data = [t for _, part in ordered for t in part]
        header = "panel,task,model,arm,rep,selection,file,line\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "openings.csv"

            def check(values):
                path.write_text(
                    header
                    + "".join(
                        ",".join(map(str, (*t.key, *values[i]))) + "\n" for i, t in enumerate(data[: len(values)])
                    )
                )
                return openings(data, path)

            rows = [(0, 0, 0), (1, 1, 0), (2, 1, 1), (2, 1, 1)]
            doc = "\n".join(evidence(ordered, check(rows)))
            self.assertIn("differed in 2/2", doc)
            self.assertIn("Substring | 2 | 1/1 | 1 | 0 | — | 1/2", doc)
            self.assertIn("Named calls | 2 | 0/1 | 2 | 2 | 1/2 | —", doc)
            self.assertNotIn("| Same |", doc)
            self.assertIn("Different | Named calls | 1/2 | 0.60000 | 4.0 | 0 | 2", doc)
            mixed = "\n".join(evidence(ordered, check([*rows[:2], (0, 0, 0), rows[-1]])))
            self.assertIn("Same | Substring | 0/1 | 0.30000 | 2.0 | 0 | 1", mixed)
            self.assertIn("Different | Named calls | 1/1 | 0.30000 | 2.0 | 0 | 1", mixed)
            for bad in (rows[:-1], [*rows[:-1], (2, 1, 0)], [(0, 1, 0), *rows[1:]], [(3, 0, 1), *rows[1:]]):
                with self.assertRaises(ValueError):
                    check(bad)
