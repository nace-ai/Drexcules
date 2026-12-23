# /// script
# requires-python = ">=3.12"
# dependencies = ["aiohttp==3.14.5", "httpx==0.28.1"]
# ///
"""Meter one attempt on loopback: forward an agent's model requests and record their usage and timing.

Only this process holds the real keys (DREX_API_KEY, OPENROUTER_API_KEY). The worker gets a one-time token and the
port, in `<directory>/worker.json`. Stop the meter with SIGINT after the worker exits; it writes
`<directory>/requests.csv` and refuses to finish an attempt with a request whose usage it could not read.

    uv run bench/meter.py drexcules sonnet /tmp/attempt-1
"""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import secrets
import signal
import time
from dataclasses import astuple, fields
from pathlib import Path

import httpx
from accounting import Request, effort, usage_of
from aiohttp import web

# The measured generators. To measure others, change these names here and in worker.py together.
MODELS = {
    "systemone": ("drex", {"drex-latest"}),
    "messages": ("sonnet", {"claude-sonnet-5-5", "anthropic/claude-sonnet-5.5"}),
    "chat/completions": ("ds", {"deepseek/deepseek-v4.1-flash-1017"}),
}
AGENTS = ("drexcules", "callosum", "pi")
CLIENT = re.compile(r"(drexcules|callosum)/[0-9][0-9A-Za-z.+-]*")
GENERATOR_HEADERS = ("anthropic-version", "anthropic-beta", "user-agent", "x-title", "http-referer")
RETURN_HEADERS = ("content-type", "retry-after", "request-id", "x-request-id")


class Response:
    """Collect cumulative usage from a JSON or SSE response. Keep no generated text."""

    def __init__(self, route: str) -> None:
        self.route, self.sse, self.buf = route, False, bytearray()
        self.usage: dict = {}
        self.backend = ""
        self.terminal = False

    def accept(self, raw: bytes) -> None:
        if raw.strip() == b"[DONE]":
            self.terminal = True
            return
        try:
            event = json.loads(raw)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        if event.get("type") == "message_stop":
            self.terminal = True
        value = event.get("message") or event
        if isinstance(value, dict):
            self.backend = value.get("model" if self.route == "drex" else "provider") or self.backend
            if isinstance(usage := value.get("usage"), dict):
                self.usage.update((k, v) for k, v in usage.items() if v is not None)

    def feed(self, chunk: bytes) -> None:
        self.buf.extend(chunk)
        if self.sse:
            while (end := self.buf.find(b"\n")) >= 0:
                line = bytes(self.buf[:end])
                del self.buf[: end + 1]
                if line.startswith(b"data:"):
                    self.accept(line[5:])

    def finish(self) -> dict:
        if self.sse:
            self.feed(b"\n")
        else:
            self.accept(bytes(self.buf))
        return usage_of(self.route, self.usage)


def micros() -> int:
    return time.monotonic_ns() // 1000


class Meter:
    def __init__(self, agent: str, model: str, folder: Path, *, limit: int | None = None) -> None:
        if agent not in AGENTS or model not in ("ds", "sonnet"):
            raise ValueError("Unknown agent or model")
        self.agent, self.model, self.directory, self.limit = agent, model, folder, limit
        self.secret = secrets.token_hex(24)
        self.start: int | None = None
        self.bodies: dict = {}
        self.submitted = self.rejected = 0
        self.completed: dict[int, Request] = {}

    def route(self, request: web.Request, data: dict) -> tuple[str, str, dict]:
        route, names = MODELS.get(request.match_info["api"], ("", set()))
        if route not in (self.model, "drex") or data.get("model") not in names:
            raise web.HTTPBadRequest(text="Unexpected route or model")
        headers = {"Content-Type": "application/json"}
        if route == "drex":
            if self.agent == "pi" or not data.get("questions"):
                raise web.HTTPBadRequest(text="Unexpected decision request")
            # Forward the harness's own name, so the console counts the traffic as the harness's.
            source = request.headers.get("X-Nace-Client", "")
            if not CLIENT.fullmatch(source) or request.headers.get("User-Agent") != source:
                raise web.HTTPBadRequest(text="Check the harness source headers")
            headers["X-Nace-Client"] = headers["User-Agent"] = source
            target, token = "https://console.nace.ai/v1/systemone", os.environ["DREX_API_KEY"]
        else:
            target = f"https://openrouter.ai/api/v1/{request.match_info['api']}"
            token = os.environ["OPENROUTER_API_KEY"]
            headers.update((k, request.headers[k]) for k in GENERATOR_HEADERS if k in request.headers)
        headers["Authorization"] = f"Bearer {token}"
        return route, target, headers

    def log(self, **record) -> None:
        # A crash log of numbers and routing only.
        with (self.directory / "requests.jsonl").open("a") as f:
            f.write(json.dumps(record) + "\n")

    async def post(self, request: web.Request, client: httpx.AsyncClient) -> web.StreamResponse:
        offered = (request.headers.get("Authorization", ""), request.headers.get("X-Api-Key", ""))
        expected = (f"Bearer {self.secret}", self.secret)
        if not any(secrets.compare_digest(v.encode(), w.encode()) for v, w in zip(offered, expected, strict=True)):
            raise web.HTTPUnauthorized()
        raw = await request.read()
        try:
            data = json.loads(raw)
            route, target, headers = self.route(request, data)
        except (ValueError, AttributeError, TypeError) as error:
            raise web.HTTPBadRequest(text="Invalid request") from error
        if self.limit is not None and self.submitted >= self.limit:
            self.rejected += 1
            raise web.HTTPPaymentRequired(text="Local meter request limit")
        self.submitted += 1
        number = self.submitted
        body = self.bodies.setdefault((route, hashlib.sha256(raw).digest()), number)
        started = micros()
        if self.start is None:
            self.start = started
        self.log(started=number, route=route)
        response, status, out = Response(route), 0, None
        try:
            async with client.stream("POST", target, content=raw, headers=headers) as upstream:
                status = upstream.status_code
                response.sse = "event-stream" in upstream.headers.get("content-type", "")
                keep = {k: upstream.headers[k] for k in RETURN_HEADERS if k in upstream.headers}
                if route == "drex":
                    result = await upstream.aread()
                    response.feed(result)
                    return web.Response(status=status, body=result, headers=keep)
                out = web.StreamResponse(status=status, headers=keep)
                await out.prepare(request)
                async for chunk in upstream.aiter_bytes():
                    response.feed(chunk)
                    await out.write(chunk)
                await out.write_eof()
                return out
        except (OSError, httpx.HTTPError):
            if out is not None and out.prepared:
                out.force_close()
                return out
            return web.Response(status=502)
        finally:
            try:
                row = Request(
                    number,
                    body,
                    started - self.start,
                    micros() - started,
                    status,
                    route,
                    response.backend,
                    effort(data),
                    len(data.get("questions", {})) if route == "drex" else 0,
                    **response.finish(),
                )
                row.validate()
                if status == 200 and (not row.input or not row.output or (response.sse and not response.terminal)):
                    raise ValueError("No final usage")
                self.completed[number] = row
                self.log(completed=astuple(row))
            except (ValueError, TypeError, AttributeError, OverflowError):
                self.log(unresolved=number, status=status)

    def export(self) -> list[Request]:
        missing = sorted(set(range(1, self.submitted + 1)) - self.completed.keys())
        if not self.submitted or missing or self.rejected:
            raise ValueError(
                f"Incomplete attempt. Sent {self.submitted}, unresolved {missing}, refused {self.rejected}"
            )
        rows = [self.completed[i] for i in sorted(self.completed)]
        with (self.directory / "requests.csv").open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(field.name for field in fields(Request))
            writer.writerows(map(astuple, rows))
        return rows


def application(meter: Meter, client: httpx.AsyncClient) -> web.Application:
    async def receive(request: web.Request) -> web.StreamResponse:
        return await meter.post(request, client)

    app = web.Application(client_max_size=32 * 1024 * 1024)
    app.router.add_post("/v1/{api:.*}", receive)
    return app


async def serve(meter: Meter) -> None:
    meter.directory.mkdir(mode=0o700)
    token = meter.directory / "worker.json"
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    async with httpx.AsyncClient(timeout=httpx.Timeout(360, connect=25), trust_env=False) as client:
        runner = web.AppRunner(application(meter, client), access_log=None, handler_cancellation=False)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            port = runner.addresses[0][1]
            token.write_text(json.dumps(dict(port=port, token=meter.secret, model=meter.model, agent=meter.agent)))
            print(f"ready {token}", flush=True)
            await stop.wait()
        finally:
            token.unlink(missing_ok=True)
            await runner.cleanup()
    rows = meter.export()
    print(
        f"{len(rows)} requests, USD {sum(r.usd for r in rows):.6f}, in {meter.directory / 'requests.csv'}", flush=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=AGENTS)
    parser.add_argument("model", choices=("ds", "sonnet"))
    parser.add_argument("directory", type=Path, help="a new private directory on the host")
    parser.add_argument("--max-requests", type=int, help="refuse more requests and mark the attempt incomplete")
    args = parser.parse_args()
    required = ["OPENROUTER_API_KEY"] + ([] if args.agent == "pi" else ["DREX_API_KEY"])
    if missing := [k for k in required if not os.environ.get(k)]:
        parser.error("Missing on the host: " + ", ".join(missing))
    try:
        asyncio.run(serve(Meter(args.agent, args.model, args.directory, limit=args.max_requests)))
    except ValueError as exc:
        parser.error(str(exc))
