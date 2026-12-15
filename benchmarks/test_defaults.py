"""The release comparison must detect changes even when import paths match."""

import tempfile
import unittest
from pathlib import Path

from defaults import policy


class ComparePackages(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.packages = [Path(root.name, name) for name in ("before", "after")]
        for package in self.packages:
            (package / "system1").mkdir(parents=True)
            (package / "workspace").mkdir()
            (package / "workspace/cells.py").write_text("limit = 20\n")
            (package / "workspace/job.py").write_text(f'cmd = ["-m", "{package.name}.workspace"]\n')
            (package / "tools.py").write_text(
                f'runner = "from {package.name}.pytool import *; import runpy; runpy.run_path("\n'
                'description = "Edit one file."\n'
            )
            for filename in ("settings", "decisions", "prompts", "state", "verification"):
                (package / f"{filename}.py").write_text("limit = 8\n")
            (package / "runtime.py").write_text(f'"""In {package.name}."""\nfrom {package.name}.state import limit\n')
            (package / "system2.py").write_text("def generate(): return 'edit'\n")
            (package / "system1/client.py").write_text("def ask(): return 0.9\n")
        self.before = policy(self.packages[0])

    def test_package_and_docstring_can_change(self):
        self.assertEqual(self.before, policy(self.packages[1]))

    def test_decisions_and_requests_must_match(self):
        for name, source in (
            ("runtime.py", "from after.settings import limit\n"),
            ("prompts.py", 'limit = 8\ncue = "answer"\n'),
            ("system2.py", "def generate(): return 'answer'\n"),
            ("system1/client.py", "def ask(): return 0.5\n"),
            ("workspace/cells.py", "limit = 21\n"),
            ("workspace/job.py", 'cmd = ["-m", "before.workspace"]\n'),
            ("tools.py", (self.packages[1] / "tools.py").read_text().replace("one file", "two files")),
        ):
            with self.subTest(name=name):
                (self.packages[1] / name).write_text(source)
                self.assertNotEqual(self.before[name], policy(self.packages[1])[name])
