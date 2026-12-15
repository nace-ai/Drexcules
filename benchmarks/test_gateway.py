# /// script
# requires-python = ">=3.12"
# dependencies = ["aiohttp==3.14.5", "httpx==0.28.1"]
# ///
"""Offline integration tests for gateway.py and the worker settings."""

import asyncio
import csv
import importlib.util
import json
import os
import tempfile
import tomllib
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from results import HERE, measured_keys
from worker import gateway_environment

EXTRAS = all(importlib.util.find_spec(p) for p in ("aiohttp", "httpx"))


class Worker(unittest.TestCase):
    def test_metered_agents_start_fresh_with_a_temporary_home(self):
        config = dict(agent="drexon", model="ds", token="1" * 48, port=8123)
        inherited = {
            "PATH": "/tools",
            "OPENROUTER_API_KEY": "private",
            "OTHER_TOKEN": "private",
            "NACE_API_KEY": "private",
            "HTTPS_PROXY": "private",
            "HOME": "/old",
            "PYTHONPATH": "/other",
            "DREXON_HOME": "/old",
            "CALLOSUM_HOME": "/old",
            "DREXON_PASS_ENV": "OTHER_TOKEN",
            "DREXON_ALLOW": "swe-exec",
            "CALLOSUM_ALLOW": "other",
            "SWE_EXEC_URL": "http://127.0.0.1:8125",
        }
        with tempfile.TemporaryDirectory() as path, patch.dict(os.environ, inherited, clear=True):
            home = Path(path)
            for agent in ("drexon", "callosum", "pi"):
                env = gateway_environment(config | {"agent": agent}, agent, "ds", home)
                self.assertEqual(env["HOME"], path)
                self.assertEqual(env["TMPDIR"], path)
                self.assertEqual(env["PATH"], "/tools")
                self.assertEqual(env["SWE_EXEC_URL"], inherited["SWE_EXEC_URL"])
                self.assertEqual(env["OPENROUTER_API_KEY"], config["token"])
                self.assertNotIn("private", env.values())
                self.assertNotIn("/old", env.values())
                self.assertFalse(env.keys() & {"DREXON_PASS_ENV", "CALLOSUM_ALLOW", "PYTHONPATH"})
                if agent == "drexon":
                    self.assertEqual(env["DREXON_HOME"], path)
                    self.assertEqual(env["DREXON_ALLOW"], "swe-exec")
                    self.assertNotIn("CALLOSUM_HOME", env)
                if agent == "pi":
                    self.assertNotIn("DREX_API_KEY", env)
            with self.assertRaises(ValueError):
                gateway_environment(config, "callosum", "ds", home)

    def test_disposable_token_and_pi_endpoints(self):
        config = dict(agent="pi", model="ds", token="1" * 48, port=8123)
        with tempfile.TemporaryDirectory() as path:
            home = Path(path)
            env = gateway_environment(config, "pi", "ds", home)
            self.assertEqual(env["OPENROUTER_API_KEY"], config["token"])
            self.assertEqual(env["PI_CODING_AGENT_DIR"], path)
            providers = json.loads((home / "models.json").read_text())["providers"]
            self.assertEqual(providers["anthropic"]["baseUrl"], "http://127.0.0.1:8123")
            self.assertEqual(providers["openrouter"]["baseUrl"], "http://127.0.0.1:8123/v1")
            with self.assertRaises(ValueError):
                gateway_environment(config, "callosum", "ds", home)
            with self.assertRaises(ValueError):
                gateway_environment(config | {"token": "invalid"}, "pi", "ds", home)
            env = gateway_environment(config | {"agent": "callosum"}, "callosum", "ds", home)
            self.assertEqual(env["DREX_BASE_URL"], providers["anthropic"]["baseUrl"])
            self.assertEqual(env["ANTHROPIC_BASE_URL"], providers["openrouter"]["baseUrl"])
            self.assertEqual(env["CALLOSUM_HOME"], path)


@unittest.skipUnless(EXTRAS, "Run uv run benchmarks/test_gateway.py for local HTTP tests")
class Gateway(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, DREX_API_KEY="private-d", OPENROUTER_API_KEY="private-g"))
        self.sent = []

    @asynccontextmanager
    async def server(self, respond, *, model="sonnet", arm="revised", limit=None, checkout=False):
        import httpx
        from aiohttp.test_utils import TestClient, TestServer
        from gateway import Meter, application

        async def handle(request):
            self.sent.append(request)
            return await respond(request)

        i = next(i for i, k in enumerate(measured_keys(), 1) if k[2:4] == (model, arm))
        self.meter = meter = Meter(i, self.folder, limit=limit, checkout=checkout)
        self.auth = {"Authorization": f"Bearer {meter.secret}"}
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client,
            TestClient(TestServer(application(meter, client), handler_cancellation=False)) as local,
        ):
            yield local

    async def test_source_checks_retry_and_inclusive_usage(self):
        import httpx

        project = tomllib.loads((HERE.parent / "pyproject.toml").read_text())["project"]
        source = f"{project['name']}/{project['version']}"
        payload = {"model": "drex-latest", "questions": {"a": {}, "b": {}}, "state": "secret-state"}
        body = {
            "model": "claude-sonnet-5-5",
            "output_config": {"effort": "low"},
            "messages": [
                {"role": "system", "content": [], "output_config": {"effort": "high"}},
                {"role": "user", "content": "Answer."},
                {"role": "system", "content": [], "output_config": {"effort": "medium"}},
            ],
        }

        async def respond(request):
            if request.url.host == "console.nace.ai":
                self.assertEqual(request.headers["X-Nace-Client"], source)
                self.assertEqual(request.headers["User-Agent"], source)
                self.assertEqual(request.headers["Authorization"], "Bearer private-d")
                return httpx.Response(
                    200, json={"model": "drex-test", "usage": {"input_tokens": 300, "output_tokens": 5}}
                )
            self.assertEqual(str(request.url), "https://openrouter.ai/api/v1/messages")
            self.assertEqual(request.headers["Authorization"], "Bearer private-g")
            self.assertNotIn("X-Api-Key", request.headers)
            if len(self.sent) == 2:
                return httpx.Response(429, headers={"retry-after": "3"})
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=(
                    b'data: {"message":{"usage":{"input_tokens":20,"cache_read_input_tokens":11,"cache_creation_input_tokens":9}}}\r\n'
                    b'data: {"usage":{"output_tokens":3},"text":"secret-reply"}\n'
                    b'data: {"usage":{"output_tokens":7}}\n'
                    b'data: {"type":"message_stop"}'
                ),
            )

        async with self.server(respond, checkout=True) as client:
            self.assertEqual(self.meter.agent, "drexon")
            url = "/v1/systemone"
            self.assertEqual((await client.post(url, json=payload)).status, 401)
            self.assertEqual((await client.post(url, json=payload, headers=self.auth)).status, 400)
            old_headers = {**self.auth, "User-Agent": "callosum/0.1.0", "X-Nace-Client": "callosum/0.1.0"}
            self.assertEqual((await client.post(url, json=payload, headers=old_headers)).status, 400)
            headers = {**self.auth, "User-Agent": source, "X-Nace-Client": source}
            self.assertEqual((await client.post(url, json=payload, headers=headers)).status, 200)
            auth = {"X-Api-Key": self.meter.secret}
            first = await client.post("/v1/messages", json=body, headers=auth)
            self.assertEqual(first.status, 429)
            self.assertEqual(first.headers["retry-after"], "3")
            result = await client.post("/v1/messages", json=body, headers=auth)
            self.assertIn("secret-reply", await result.text())
        records = self.meter.export()
        self.assertEqual([(r.number, r.body, r.status) for r in records], [(1, 1, 200), (2, 2, 429), (3, 2, 200)])
        self.assertEqual(records[0].questions, 2)
        self.assertEqual(records[2].effort, "medium")
        self.assertEqual((records[2].input, records[2].output), (40, 7))
        self.assertAlmostEqual(records[2].usd, (20 * 2 + 11 * 0.1 + 9 * 2.5 + 7 * 10) / 1e6)
        for path in self.folder.iterdir():
            raw = path.read_text()
            for value in ("secret-state", "secret-reply", self.meter.secret, "private-d", "private-g"):
                self.assertNotIn(value, raw)
        with (self.folder / "requests.csv").open() as f:
            self.assertEqual(len(list(csv.DictReader(f))), 3)

    async def test_out_of_order_completion_and_repeated_body(self):
        import httpx

        first = asyncio.Event()
        release = asyncio.Event()

        async def respond(request):
            if len(self.sent) == 1:
                first.set()
                await release.wait()
            return httpx.Response(
                200,
                json={
                    "provider": "example",
                    "usage": {
                        "prompt_tokens": 11,
                        "completion_tokens": 5,
                        "prompt_tokens_details": {"cached_tokens": 4},
                        "cost": 0.0007,
                    },
                },
            )

        async with self.server(respond, model="ds", arm="pi") as client:

            async def send():
                return await client.post(
                    "/v1/chat/completions",
                    headers=self.auth,
                    json={"model": "deepseek/deepseek-v4.1-flash-1017", "reasoning": {"effort": "high"}},
                )

            future = asyncio.create_task(send())
            await asyncio.wait_for(first.wait(), 1)
            try:
                self.assertEqual((await send()).status, 200)
            finally:
                release.set()
            self.assertEqual((await future).status, 200)
        a, b = self.meter.export()
        self.assertEqual((a.number, b.number, a.body, b.body), (1, 2, 1, 1))
        self.assertGreaterEqual(a.duration_us, b.duration_us)
        self.assertEqual((a.start_us, a.effort, a.input, a.cache_read, a.usd), (0, "high", 11, 4, 0.0007))

    async def test_meter_preserves_measured_build_identity_and_rejects_mixed_headers(self):
        import httpx
        from gateway import CLIENT

        async def respond(request):
            self.assertEqual(request.headers["X-Nace-Client"], "callosum/0.1.0")
            self.assertEqual(request.headers["User-Agent"], "callosum/0.1.0")
            return httpx.Response(200, json={"usage": {"input_tokens": 43, "output_tokens": 1}})

        payload = {"model": "drex-latest", "questions": {"a": {}}}
        async with self.server(respond) as client:
            self.assertEqual(self.meter.agent, "callosum")
            for ua, status in ((CLIENT, 400), ("callosum/0.1.0", 200)):
                headers = {**self.auth, "X-Nace-Client": "callosum/0.1.0", "User-Agent": ua}
                result = await client.post("/v1/systemone", headers=headers, json=payload)
                self.assertEqual(result.status, status)
        self.assertEqual(len(self.sent), 1)

    async def test_cannot_select_the_checkout_for_pi(self):
        from gateway import Meter

        i = next(i for i, k in enumerate(measured_keys(), 1) if k[3] == "pi")
        with self.assertRaisesRegex(ValueError, "--checkout"):
            Meter(i, self.folder, checkout=True)

    async def test_disconnect_does_not_erase_a_decision_charge(self):
        import httpx
        from gateway import CLIENT

        started, finish = asyncio.Event(), asyncio.Event()

        async def respond(request):
            started.set()
            await finish.wait()
            return httpx.Response(200, json={"usage": {"input_tokens": 420, "output_tokens": 5}})

        async with self.server(respond, checkout=True) as client:

            async def send():
                return await client.post(
                    "/v1/systemone",
                    headers={**self.auth, "X-Nace-Client": CLIENT, "User-Agent": CLIENT},
                    json={"model": "drex-latest", "questions": {"q": {}}},
                )

            task = asyncio.create_task(send())
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            recorded = asyncio.Event()
            append = self.meter.append

            def record(**data):
                append(**data)
                recorded.set()

            self.meter.append = record
            finish.set()
            await asyncio.wait_for(recorded.wait(), 2)
        [row] = self.meter.export()
        self.assertEqual((row.input, row.output), (420, 5))

    async def test_no_export_of_partial_counts_when_the_generator_stream_breaks(self):
        import httpx

        async def respond(request):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=b'data: {"usage":{"input_tokens":20,"output_tokens":3}}\n',
            )

        async with self.server(respond) as client:
            r = await client.post("/v1/messages", headers=self.auth, json={"model": "claude-sonnet-5-5"})
            self.assertEqual(r.status, 200)
        with self.assertRaisesRegex(ValueError, r"unresolved \[1\]"):
            self.meter.export()

    async def test_no_export_when_the_price_is_unknown_or_the_limit_interferes(self):
        import httpx

        async def respond(request):
            return httpx.Response(200, content=b"partial")

        async with self.server(respond, limit=1) as client:
            for expected in [200, 402]:
                r = await client.post("/v1/messages", headers=self.auth, json={"model": "claude-sonnet-5-5"})
                self.assertEqual(r.status, expected)
        self.assertEqual(len(self.sent), 1)
        with self.assertRaisesRegex(ValueError, r"unresolved \[1\], refused 1"):
            self.meter.export()
        self.assertFalse((self.folder / "requests.csv").exists())


if __name__ == "__main__":
    unittest.main()
