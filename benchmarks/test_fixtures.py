"""Offline checks for the public fixture kit, including pi's mid-run event protocol."""

import asyncio
import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from benchmark_request import TERMINAL, VERIFIED, request
from prepare import CASES, HERE, MANIFEST, git, prepare
from results import PANELS
from worker import command, event, rpc, run


class Fixtures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_manifest(self):
        panels = ("code", "doc", "doc2", "edits", "bigh", "bighw")
        tasks = {task for panel in panels for task in PANELS[panel]["tasks"]}
        self.assertEqual(tasks | {"reword_q03"}, CASES.keys())
        for case in CASES.values():
            case["prompt"].format(port=4567)
            self.assertNotIn("$TASK", case["check"])
            for name in re.findall(r'"\$CHECKS"/([\w.]+)', case["check"]):
                self.assertTrue((HERE / "checks" / name).is_file(), name)
        lines = (HERE / "papers.sha256").read_text().splitlines()
        self.assertEqual(len(lines), 867)
        self.assertEqual(len({line.split()[1] for line in lines}), 867)
        for line in lines:
            self.assertRegex(line, r"^[0-9a-f]{64}  \d{4}\.\d{5}v\d+\.pdf$")

    def test_terminal_prompt_and_single_turn_flags(self):
        self.assertEqual((len(TERMINAL), len(VERIFIED)), (16, 73))
        task = sorted(TERMINAL)[0]
        folder = self.root / task
        folder.mkdir()
        file = folder / "instruction.md"
        body = "--do-work\n\n# Retain this canary example.\n"
        file.write_text("<!-- task-canary -->\n# CANARY\n \n" + body)
        job = request(self.root, task)
        self.assertEqual(job, {"prompt": body, "say": [], "timeout": 3600, "single": True})
        flags = command("pi", "ds", job)
        self.assertEqual(flags[1:5], ["-p", "--no-session", "--mode", "json"])
        self.assertIn("--no-approve", flags)
        self.assertEqual(flags[-2:], ["--", body])
        self.assertEqual(command("callosum", "ds", job)[-2:], ["-p", body])
        with self.assertRaises(ValueError):
            command("pi", "ds", dict(job, say=[[1, "follow up"]]))
        file.write_text("# canary\n")
        with self.assertRaises(ValueError):
            request(self.root, task)
        with self.assertRaises(ValueError):
            request(self.root, "../outside")

    def test_verified_prompt_contains_only_problem_statement(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("DuckDB is optional when generating reports")
        task = sorted(VERIFIED)[0]
        dataset = self.root / "test.parquet"
        with duckdb.connect() as con:
            con.execute("CREATE TABLE issues(instance_id TEXT, problem_statement TEXT, patch TEXT)")
            con.execute(
                "INSERT INTO issues VALUES (?, ?, ?), ('other', 'secret', 'secret')",
                [task, "  fix `x` {issue} \n", "secret"],
            )
            con.execute("COPY issues TO ? (FORMAT parquet)", [str(dataset)])
        job = request(dataset, task)
        self.assertTrue(job["single"])
        self.assertEqual(job["timeout"], 1500)
        self.assertIn("<pr_description>\nfix `x` {issue}\n</pr_description>", job["prompt"])
        self.assertIn("swe-exec", job["prompt"])
        self.assertNotIn("secret", job["prompt"])
        with self.assertRaises(ValueError):
            request(dataset, sorted(VERIFIED)[1])

    def test_ranking_reuses_one_fingerprint_without_changing_the_candidates(self):
        from statistics import median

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
        from statistics import median

        with (HERE / "tree.csv").open() as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 12)
        for arm, first, rebuild in [("current", 8.24, 1.92), ("baseline", 7.99, 1.83)]:
            for stage, elapsed in [("first", first), ("unchanged", rebuild)]:
                times = [float(row["full_s"]) for row in rows if row["arm"] == arm and row["stage"] == stage]
                self.assertEqual(len(times), 3)
                self.assertEqual(round(median(times), 2), elapsed)
        for row in rows:
            fields = ("files", "chunks", "passages", "json_bytes", "sqlite_bytes")
            self.assertEqual([int(row[k]) for k in fields], [4588, 40972, 42490, 98856982, 24485888])
            self.assertAlmostEqual(float(row["full_s"]), float(row["index_s"]) + float(row["lexical_s"]), delta=0.00011)

    def test_index_timings(self):
        from statistics import median

        for file, arm, hashes, times in [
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
        with (HERE / "index-deltas.csv").open() as source:
            changes = list(csv.DictReader(source))
        self.assertEqual(len({(r["paper"], r["page"]) for r in changes}), 12)
        self.assertEqual(len({r["paper"] for r in changes}), 2)
        self.assertTrue(all(r["changed_title"] == "0" and r["before_sha256"] != r["after_sha256"] for r in changes))
        self.assertEqual([sum(int(r[f"{key}_chars"]) for r in changes) for key in ("before", "after")], [45667, 48699])

    def test_index_deltas_require_matching_passages_and_omit_contents(self):
        import hashlib
        import sqlite3
        from contextlib import closing

        from time_index import changes

        left, right = self.root / "old", self.root / "new"
        for path, word in [(left, "old text"), (right, "new text")]:
            home = path / ".callosum_workspace"
            home.mkdir(parents=True)
            with closing(sqlite3.connect(home / "index.sqlite")) as con, con:
                con.executescript("""
                    CREATE TABLE files(state);
                    CREATE TABLE passages(path, page, title, body);
                    INSERT INTO passages VALUES ('a.pdf', 2, '', 'same');
                """)
                con.execute("INSERT INTO passages VALUES ('a.pdf',1,?,?)", [word, word])
        self.assertEqual(changes(left, left), [])
        (diff,) = changes(left, right)
        self.assertEqual((diff["paper"], diff["page"], diff["changed_title"]), ("a.pdf", 1, 1))
        self.assertEqual(diff["after_sha256"], hashlib.sha256(b"new text").hexdigest())
        self.assertNotIn("text", str(diff))
        with closing(sqlite3.connect(home / "index.sqlite")) as con, con:
            con.execute("UPDATE passages SET page=3 WHERE page=1")
        with self.assertRaisesRegex(ValueError, "alignment"):
            changes(left, right)

    def test_index_hash_preserves_page_boundaries_and_ignores_previews(self):
        import hashlib
        import sqlite3
        from contextlib import closing

        from time_index import inspect_index, measure

        home = self.root / "papers #1 ?" / ".callosum_workspace"
        home.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "existing index"):
            measure(home.parent, [])
        with closing(sqlite3.connect(home / "index.sqlite")) as con:
            con.executescript("""
                CREATE TABLE files(state);
                INSERT INTO files VALUES ('indexed'), ('failed');
                CREATE TABLE passages(path, page, title, body);
                INSERT INTO passages VALUES ('a', 0, 'a', 'preview'), ('a', 2, '', 'c'), ('a', 1, '', 'ab');
            """)
            initial = inspect_index(home.parent)
            self.assertEqual(initial["states"], {"failed": 1, "indexed": 1})
            self.assertEqual(initial["passages"], 2)
            expected = b'["a",1,"","ab"]\n["a",2,"","c"]\n'
            self.assertEqual(initial["sha256"], hashlib.sha256(expected).hexdigest())
            con.executescript("UPDATE passages SET body='new' WHERE page=0;")
            self.assertEqual(initial, inspect_index(home.parent))
            con.executescript("UPDATE passages SET body='a' WHERE page=1; UPDATE passages SET body='bc' WHERE page=2;")
            self.assertNotEqual(initial["sha256"], inspect_index(home.parent)["sha256"])

    def test_small_inputs_use_separate_worktrees_and_no_grading_files(self):
        for name, spec in CASES.items():
            if spec["source"] not in MANIFEST["files"]:
                continue
            output = self.root / name
            with redirect_stdout(io.StringIO()):
                prepare(name, output, port=4321)
            work = output / "work"
            self.assertFalse((work / "check.sh").exists())
            self.assertFalse((work / "request.json").exists())
            with self.assertRaises(FileExistsError):
                prepare(name, output, port=4321)
            request = json.loads((output / "request.json").read_text())
            self.assertEqual(request["say"], spec.get("say", []))
            self.assertEqual(request["prompt"], spec["prompt"].format(port=4321))
            self.assertNotIn(spec["check"], request["prompt"])
        self.assertTrue(os.access(self.root / "status/work/slow_tests.sh", os.X_OK))
        self.assertEqual((self.root / "rename/work/shop/__init__.py").read_text(), "")
        with self.assertRaisesRegex(ValueError, "port"):
            prepare("server", self.root / "unused")
        self.assertFalse((self.root / "unused").exists())

    def test_git_snapshot_from_a_bare_repository(self):
        from prepare import snapshot

        src = self.root / "src"
        src.mkdir()
        git(src, "init", "-q", "--template=", "-b", "main")
        (src / "file.txt").write_text("hello")
        git(src, "add", "file.txt")
        git(src, "-c", "user.name=test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
        sha = git(src, "rev-parse", "HEAD")
        bare = self.root / "bare"
        git(src, "clone", "-q", "--bare", "--local", ".", str(bare))
        work = self.root / "checkout"
        snapshot(bare, sha, work)
        self.assertEqual(git(work, "rev-parse", "HEAD^{tree}"), git(src, "rev-parse", "HEAD^{tree}"))
        self.assertFalse((bare / "index").exists())

    def test_answer_and_status_checks(self):
        events = self.root / "events.jsonl"
        for answer, expected in (("12 tests passed", 0), ("Did some work", 1)):
            events.write_text(
                "".join(
                    json.dumps({"t": i, "type": kind, "text": text}) + "\n"
                    for i, (kind, text) in enumerate(
                        [("user", "start"), ("user", "how is it going?"), ("agent", answer)]
                    )
                )
            )
            for file, options in (("status.py", []), ("answer_check.py", ["12", "tests|checks"])):
                result = subprocess.run(
                    [sys.executable, HERE / "checks" / file, *options],
                    env={**os.environ, "EVENTS": str(events)},
                    capture_output=True,
                )
                self.assertEqual(result.returncode, expected, result.stderr)


class Adapter(unittest.IsolatedAsyncioTestCase):
    def test_defaults_and_settings(self):
        job = {"prompt": "word", "say": [[7, "how?"]]}
        current = command("callosum", "sonnet", job)
        self.assertEqual(
            current,
            [
                "callosum",
                "--json",
                "-m",
                "anthropic/claude-sonnet-5-5",
                "--effort",
                "medium",
                "-p",
                "word",
                "--say",
                "7:how?",
            ],
        )
        self.assertEqual(current[1:], command("callosum", "sonnet", job, "/older")[1:])
        pi = command("pi", "ds", job)
        self.assertIn("--no-extensions", pi)
        self.assertEqual(pi[-2:], ["--thinking", "high"])

    def test_tool_events(self):
        self.assertEqual(event({"type": "turn_start"}), {"type": "s2_start"})
        self.assertEqual(
            event(
                {"type": "tool_execution_start", "toolName": "bash", "toolCallId": "a", "args": {"command": "cat file"}}
            )["summary"],
            "cat file",
        )
        self.assertEqual(
            event(
                {
                    "type": "tool_execution_end",
                    "toolCallId": "a",
                    "result": {"content": [{"type": "text", "text": "hello"}]},
                }
            )["content"],
            "hello",
        )

    async def test_steering_waits_for_ack_after_an_early_settle(self):
        stdout = asyncio.StreamReader()
        sent = []

        class Pipe:
            def write(self, line):
                sent.append(json.loads(line))
                for response in [
                    {"type": "agent_settled"},
                    {"type": "response", "command": "prompt", "success": True},
                    {
                        "type": "message_end",
                        "message": {"role": "assistant", "content": [{"type": "text", "text": f"reply {len(sent)}"}]},
                    },
                    {"type": "agent_settled"},
                ]:
                    stdout.feed_data((json.dumps(response) + "\n").encode())

            async def drain(self):
                await asyncio.sleep(0)

        proc = SimpleNamespace(stdin=Pipe(), stdout=stdout)
        stream = io.StringIO()
        with redirect_stdout(stream):
            rc = await asyncio.wait_for(rpc(proc, {"prompt": "start", "say": [[0.01, "stop"]]}), 1)
        self.assertEqual(rc, 0)
        self.assertEqual([item["message"] for item in sent], ["start", "stop"])
        self.assertTrue(all(item["streamingBehavior"] == "steer" for item in sent))
        self.assertEqual(
            [json.loads(line)["text"] for line in stream.getvalue().splitlines()],
            ["start", "reply 1", "stop", "reply 2"],
        )

    async def test_timeout_reaps_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "agent"
            fake.write_text("#!/bin/sh\nexec sleep 12\n")
            fake.chmod(0o700)
            args = SimpleNamespace(agent="callosum", model="ds", binary=str(fake), work=folder)
            job = {"prompt": "test", "say": [], "timeout": 0.05}
            self.assertEqual(await asyncio.wait_for(run(args, job), 3), 124)
