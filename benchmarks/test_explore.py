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
                page(invalid)

    def test_escaped_tasks_and_all_prices(self):
        name = '</script><script src="https://example.org/">'
        rows = [trial(a, task=name, passed=int(a != "current"), s1_input=0 if a == "pi" else 3000) for a in ARMS]
        rendered = page(rows)
        self.assertNotIn(name, rendered)
        data = json.loads(rendered.partition('id="data">')[2].partition("</script>")[0])
        items = [dict(zip(data["columns"], values, strict=True)) for values in data["trials"]]
        self.assertEqual(len(items), len(ARMS))
        for t, item in zip(rows, items, strict=True):
            self.assertEqual(item["task"], name)
            self.assertEqual(item["passed"], t.passed)
            for field in ("usd", "fixed_usd", "legacy_usd"):
                self.assertEqual(item[field], getattr(t, field))
