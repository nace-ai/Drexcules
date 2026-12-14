"""Coverage and consistency checks for replayed, truncated event streams."""

import unittest
from dataclasses import replace

from context_report import Replay, matched, replayed, report
from test_report import trial


def replay(policy):
    return Replay(
        origin="candidate",
        task="a",
        model="ds",
        rep=1,
        policy=policy,
        tokens=80_000,
        results=3,
        at_limit=1,
        chars=9500,
        considered=2,
        judged=1 if policy == "current" else 2,
        unanswered=0,
        removed=1,
        saved=2200,
        asks=1,
        failures=0,
        requests=2,
        limited=1,
        http_errors=1,
        input=10000,
        output=55,
        seconds=1.05,
    )


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.current = replay("current")
        self.previous = replay("baseline")
        self.source = trial("candidate", task="a", panel="tb-ext", compactions=3)

    def test_replay_batch_excludes_later_builds_and_tasks(self):
        first = replace(self.source, task="fin-saccr-rwa")
        late = replace(first, arm="current")
        other = replace(first, task="cad-model")
        self.assertEqual(replayed([first, late, other]), [first])

    def test_select_one_prefix_per_eligible_run(self):
        traces = [
            self.source,
            trial("pi", task="a", panel="tb-ext"),
            trial("current", task="a", panel="tb-ext"),
            trial("current", task="a", panel="swe-light", compactions=1),
        ]
        pairs = matched([self.current, self.previous], traces)
        self.assertEqual(len(pairs), 1)
        text = "\n".join(report(pairs))
        self.assertIn("$0.00040", text)
        self.assertIn("| Candidate | 1 | 0 | 1 | 0 |", text)

    def test_incomplete_duplicate_and_mismatched_replays(self):
        for rows in (
            [self.current],
            [self.current, self.previous, self.current],
            [self.current, replace(self.previous, chars=9300)],
            [self.current, replace(self.previous, origin="baseline")],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                matched(rows, [self.source])

    def test_accounting_and_batch_limit(self):
        for overrides in (
            dict(requests=0),
            dict(saved=11000),
            dict(tokens=79000),
            dict(seconds=float("inf")),
            dict(asks=2),
            dict(input=-1),
            dict(policy="baseline"),
            dict(results=33, considered=33, judged=33, asks=5, requests=5, chars=80000),
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                replace(self.current, **overrides).validate()
