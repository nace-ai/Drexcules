"""Check standalone report generation without network, model access or a browser dependency."""

import json
import unittest

from explore import page
from results import ARMS
from test_report import trial


class TestExplorer(unittest.TestCase):
    def test_no_incomplete_comparisons(self):
        rows = [trial(a) for a in ARMS]
        for invalid in ([], rows[1:], rows + rows[:1]):
            with self.assertRaises(ValueError):
                page(invalid, archive=True)

    def test_escaped_tasks_and_all_prices(self):
        name = '</script><script src="https://example.org/">'
        rows = [trial(a, task=name, passed=int(a != "current"), s1_input=0 if a == "pi" else 3000) for a in ARMS]
        rendered = page(rows, archive=True)
        self.assertNotIn(name, rendered)
        data = json.loads(rendered.partition('id="data">')[2].partition("</script>")[0])
        items = [dict(zip(data["columns"], values, strict=True)) for values in data["trials"]]
        self.assertEqual(len(items), len(ARMS))
        for t, item in zip(rows, items, strict=True):
            self.assertEqual(item["task"], name)
            self.assertEqual(item["passed"], t.passed)
            for field in ("usd", "fixed_usd", "legacy_usd"):
                self.assertEqual(item[field], getattr(t, field))

    def test_default_view_matches_the_readme(self):
        from unittest.mock import patch

        from results import FOLLOWUP

        archive = [trial(a) for a in ARMS] + [trial(a, panel="tb-ext") for a in ARMS]
        with self.assertRaisesRegex(ValueError, "comparison"):
            page(archive)
        with patch.dict(FOLLOWUP, revision="abcdef0123"):
            doc = page([*archive, trial("revised", passed=0)])
        data = json.loads(doc.partition('id="data">')[2].partition("</script>")[0])
        self.assertEqual(data["version"], "abcdef0")
        self.assertEqual(data["arms"], ["current", "pi"])
        self.assertEqual(data["suites"], {"Everyday coding": ["code"]})
        deltas = data["intervals"]["Everyday coding"]["ds"]
        self.assertEqual(deltas["usd"][0], "-100.0 [-100.0, -100.0]")
        self.assertEqual(deltas["usd"][1], "-3.3 [-3.3, -3.3]")
        rows = [dict(zip(data["columns"], row, strict=True)) for row in data["trials"]]
        self.assertEqual(sorted((t["arm"], t["passed"]) for t in rows), [("current", 0), ("pi", 1)])

    def test_opens_on_reserved_set_and_preserves_the_difference_between_batches_and_questions(self):
        rows = [
            trial(
                arm, panel=panel, task=panel, s1_requests=0 if arm == "pi" else 2, s1_questions=0 if arm == "pi" else 9
            )
            for panel in ("code", "swe-24", "swe-extra")
            for arm in ("revised", "pi")
        ]
        doc = page(rows)
        data = json.loads(doc.partition('id="data">')[2].partition("</script>")[0])
        self.assertEqual(data["suites"][data["first"]], ["swe-extra"])
        items = [dict(zip(data["columns"], row, strict=True)) for row in data["trials"]]
        self.assertEqual({(t["s1_requests"], t["s1_questions"]) for t in items}, {(2, 9), (0, 0)})

    def test_activity_follows_the_original_request_ledger_when_labels_change(self):
        from types import SimpleNamespace

        rows = [trial(a) for a in (*ARMS, "revised")]
        calls = {t.key: [SimpleNamespace(start_us=0, duration_us=(i + 1) * 100_000)] for i, t in enumerate(rows)}
        for archive in (True, False):
            html = page(rows, archive=archive, requests=calls)
            payload = json.loads(html.partition('id="data">')[2].partition("</script>")[0])
            by_arm = {
                t["arm"]: t for t in (dict(zip(payload["columns"], row, strict=True)) for row in payload["trials"])
            }
            self.assertEqual(by_arm["current"]["gateway_s"], 0.5)
            self.assertEqual(by_arm["current"]["outside_min_s"], 1.5)
            self.assertEqual(by_arm["pi"]["gateway_s"], 0.3)
            if archive:
                self.assertEqual(by_arm["frozen"]["gateway_s"], 0.1)
            else:
                self.assertNotIn("frozen", by_arm)
        del calls[rows[-1].key]
        with self.assertRaises(KeyError):
            page(rows, requests=calls)

    def test_repricing_changes_the_efficiency_interval_but_preserves_passes_and_time(self):
        from explore import intervals

        rows = [trial("current", s1_input=1_000_000, s2_usd=0.12), trial("pi", s2_usd=0.2)]
        cells = intervals(rows)["Everyday coding"]["ds"]
        for field in (0, 3):
            self.assertEqual(len({r[field] for r in cells.values()}), 1)
        self.assertEqual(cells["usd"][2], "-20.0 [-20.0, -20.0]")
        self.assertEqual(cells["legacy_usd"][2], "-10.0 [-10.0, -10.0]")
        self.assertEqual(len({r[1] for r in cells.values()}), 3)

    def test_frozen_agent_is_an_extra_comparator_only_for_rerun_tasks(self):
        from explore import display

        primary = [trial(a) for a in ARMS]
        terminal = [trial(a, panel="tb-ext") for a in ARMS]
        revised = trial("revised", passed=0)
        rows = [*primary, *terminal, revised]
        view = list(display(rows))
        self.assertEqual(len(view), 9)
        self.assertEqual([r.passed for r in view if r.panel == "code" and r.arm == "current"], [0])
        self.assertEqual([r.passed for r in view if r.arm == "frozen"], [1])
        self.assertEqual([r for r in view if r.panel == "tb-ext"], terminal)
        with self.assertRaises(ValueError):
            list(display([*rows, trial("revised", panel="tb-ext")]))
        with self.assertRaises(ValueError):
            list(display([*rows, *(trial(a, rep=2) for a in ARMS)]))
