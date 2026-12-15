# /// script
# requires-python = ">=3.12"
# dependencies = ["aiohttp==3.14.5", "httpx==0.28.1"]
# ///
"""Meter one isolated worker on loopback. Only this process needs real provider keys."""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import secrets
import signal
import time
import tomllib
from dataclasses import astuple, fields
from pathlib import Path

import httpx
from accounting import Request
from aiohttp import web
from results import HERE, measured_keys
from usage import observed

MODELS = {
    "systemone": ("drex", {"drex-latest"}),
    "messages": ("sonnet", {"claude-sonnet-5-5", "anthropic/claude-sonnet-5.5"}),
    "chat/completions": ("ds", {"deepseek/deepseek-v4.1-flash-1017"}),
}
PROJECT = tomllib.loads((HERE.parent / "pyproject.toml").read_text())["project"]
CLIENT = f"{PROJECT['name']}/{PROJECT['version']}"
# All measured releases predate the package rename. Forward their actual identity,
# even when running the meter from a newer checkout.
MEASURED_CLIENT = "callosum/0.1.0"
GENERATOR_HEADERS = ("anthropic-version", "anthropic-beta", "user-agent", "x-title", "http-referer")
RETURN_HEADERS = ("content-type", "retry-after", "request-id", "x-request-id")


def micros():
    return time.monotonic_ns() // 1000


def effort(data):
    # pi holds the prefix steady and puts the active effort in a trailing system message.
    for message in reversed(data.get("messages") or []):
        if isinstance(message, dict) and message.get("role") == "system":
            level = (message.get("output_config") or {}).get("effort")
            if level:
                return level
    for field in ("reasoning_effort", "reasoning", "output_config"):
        setting = data.get(field)
        if isinstance(setting, str):
            return setting
        if isinstance(setting, dict) and setting.get("effort"):
            return setting["effort"]
    return ""


class Response:
    """Collect cumulative usage from JSON or SSE. Don't retain generated text."""

    def __init__(self, route, sse):
        self.route = route
        self.sse = sse
        self.buf = bytearray()
        self.usage = {}
        self.backend = ""
        self.terminal = False

    def accept(self, raw):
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
        if not isinstance(value, dict):
            return
        self.backend = value.get("model" if self.route == "drex" else "provider") or self.backend
        if isinstance(usage := value.get("usage"), dict):
            self.usage.update((key, val) for key, val in usage.items() if val is not None)

    def feed(self, chunk):
        self.buf.extend(chunk)
        if self.sse:
            while (end := self.buf.find(b"\n")) >= 0:
                line = self.buf[:end]
                del self.buf[: end + 1]
                if line.startswith(b"data:"):
                    self.accept(line[5:])

    def finish(self):
        if self.sse:
            self.feed(b"\n")
        else:
            self.accept(self.buf)
        return observed(self.route, [{"usage": self.usage}])


class Meter:
    def __init__(self, attempt, folder, *, limit=None, checkout=False):
        keys = list(measured_keys())
        if not 1 <= attempt <= len(keys):
            raise ValueError(f"Expected an attempt in 1..{len(keys)}")
        self.key = keys[attempt - 1]
        if checkout and self.key[3] == "pi":
            raise ValueError("--checkout requires a Drexon attempt")
        self.agent = "pi" if self.key[3] == "pi" else "drexon" if checkout else "callosum"
        self.attempt = attempt
        self.secret = secrets.token_hex(24)
        self.directory = folder
        self.limit = limit
        self.start = None
        self.bodies = {}
        self.submitted = 0
        self.completed = {}
        self.rejected = 0

    def route(self, request, data):
        generator, pi = self.key[2], self.key[3] == "pi"
        api = request.match_info["api"]
        route, names = MODELS.get(api, ("", set()))
        if route not in (generator, "drex") or data.get("model") not in names:
            raise web.HTTPBadRequest(text="Unexpected route or model")
        headers = {"Content-Type": "application/json"}
        if route == "drex":
            if pi or not data.get("questions"):
                raise web.HTTPBadRequest(text="Unexpected decision request")
            source = request.headers.get("X-Nace-Client")
            expected = CLIENT if self.agent == "drexon" else MEASURED_CLIENT
            if source != expected or request.headers.get("User-Agent") != source:
                raise web.HTTPBadRequest(text="Check the harness source headers")
            headers["X-Nace-Client"] = headers["User-Agent"] = source
            target = "https://console.nace.ai/v1/systemone"
            token = os.environ["DREX_API_KEY"]
        else:
            target = f"https://openrouter.ai/api/v1/{api}"
            token = os.environ["OPENROUTER_API_KEY"]
            headers.update((k, request.headers[k]) for k in GENERATOR_HEADERS if k in request.headers)
        headers["Authorization"] = f"Bearer {token}"
        return route, target, headers

    def append(self, **record):
        # This private crash log contains only numbers and routing metadata.
        with (self.directory / "requests.jsonl").open("a") as f:
            f.write(json.dumps(record) + "\n")

    async def post(self, request, client):
        if not any(
            secrets.compare_digest(value.encode(), expected.encode())
            for value, expected in (
                (request.headers.get("Authorization", ""), f"Bearer {self.secret}"),
                (request.headers.get("X-Api-Key", ""), self.secret),
            )
        ):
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
        self.append(started=number, route=route)
        response = Response(route, False)
        status = 0
        out = None
        try:
            async with client.stream("POST", target, content=raw, headers=headers) as upstream:
                status = upstream.status_code
                response.sse = "event-stream" in upstream.headers.get("content-type", "")
                keep = {k: upstream.headers[k] for k in RETURN_HEADERS if k in upstream.headers}
                if route == "drex":
                    # A losing speculative request may still have used tokens.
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
                usage = response.finish()
                row = Request(
                    self.attempt,
                    number,
                    body,
                    started - self.start,
                    micros() - started,
                    status,
                    route,
                    response.backend,
                    effort(data),
                    len(data.get("questions", {})) if route == "drex" else 0,
                    **usage,
                    recovered=0,
                )
                row.validate()
                if status == 200 and (not row.input or not row.output or (response.sse and not response.terminal)):
                    raise ValueError("No final usage")
                self.completed[number] = row
                self.append(completed=astuple(row))
            except (ValueError, TypeError, AttributeError, OverflowError):
                self.append(unresolved=number, status=status)

    def export(self):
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


def application(meter, client):
    async def receive(request):
        return await meter.post(request, client)

    app = web.Application(client_max_size=32 * 1024 * 1024)
    app.router.add_post("/v1/{api:.*}", receive)
    return app


async def serve(meter):
    directory = meter.directory
    directory.mkdir(mode=0o700)
    token = directory / "worker.json"
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    async with httpx.AsyncClient(timeout=httpx.Timeout(360, connect=25), trust_env=False) as client:
        runner = web.AppRunner(application(meter, client), access_log=None, handler_cancellation=False)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            config = dict(port=runner.addresses[0][1], token=meter.secret, model=meter.key[2], agent=meter.agent)
            token.write_text(json.dumps(config))
            print(
                f"{meter.agent} {meter.key} ready. Supply {token} only to its worker. Stop with Ctrl+C after it exits.",
                flush=True,
            )
            await stop.wait()
        finally:
            token.unlink(missing_ok=True)
            await runner.cleanup()
    rows = meter.export()
    print(f"{len(rows)} requests, estimated USD {sum(r.usd for r in rows):.6f}. See {directory / 'requests.csv'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=int, help="One-based position in results.measured_keys()")
    parser.add_argument("directory", type=Path, help="New private output directory on the host")
    parser.add_argument("--max-requests", type=int, help="Refuse extra requests and mark the attempt incomplete")
    parser.add_argument(
        "--checkout", action="store_true", help="Use the drexon package from this checkout for a new measurement"
    )
    args = parser.parse_args()
    try:
        study = Meter(args.attempt, args.directory, limit=args.max_requests, checkout=args.checkout)
    except ValueError as exc:
        parser.error(str(exc))
    if args.max_requests is not None and args.max_requests < 1:
        parser.error("--max-requests must be positive")
    required = ["OPENROUTER_API_KEY"]
    if study.key[3] != "pi":
        required.append("DREX_API_KEY")
    if missing := [k for k in required if not os.environ.get(k)]:
        parser.error("Missing on the host: " + ", ".join(missing))
    try:
        asyncio.run(serve(study))
    except ValueError as exc:
        parser.error(str(exc))
