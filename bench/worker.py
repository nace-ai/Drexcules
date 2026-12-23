"""Run one prepared request with one agent, and print its events as JSON lines. This adapter is not a sandbox.

    python bench/worker.py drexcules sonnet WORK --gateway METER/worker.json < request.json > events.jsonl

Drexcules prints its own event stream. pi runs in RPC mode, and its messages are mapped to the same events, so the
graders read both alike; a follow-up message reaches pi as a steer, at the same second as for Drexcules.
"""

import argparse
import asyncio
import contextlib
import json
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

MODELS = {
    "ds": ("openrouter/deepseek/deepseek-v4.1-flash-1017", "high"),
    "sonnet": ("anthropic/claude-sonnet-5-5", "medium"),
}
AGENTS = ("drexcules", "callosum", "pi")  # callosum: the measured revision, before the renames
# The host holds the real provider credentials. Only the worker paths, locale,
# toolchain and test relay belong in the metered subprocess.
WORKER_SETTINGS = (
    "PATH",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "SHELL",
    "TERM",
    "USER",
    "LOGNAME",
    "PYTHONUTF8",
    "PYTHONDONTWRITEBYTECODE",
    "PIP_NO_INDEX",
    "UV_CACHE_DIR",
    "UV_LINK_MODE",
    "UV_OFFLINE",
    "UV_PYTHON",
    "UV_PYTHON_DOWNLOADS",
    "UV_PYTHON_INSTALL_DIR",
    "SWE_EXEC_IMAGE",
    "DOCKER_HOST",
    "SWE_EXEC_BASE",
)
PI_ISOLATION = (
    "--no-context-files",
    "--no-skills",
    "--no-prompt-templates",
    "--no-extensions",
    "--no-mcp",
    "--no-approve",
)


def command(agent: str, model: str, job: dict, binary: str | None = None) -> list[str]:
    if agent not in AGENTS:
        raise ValueError("Unknown agent")
    name, effort = MODELS[model]
    if agent == "pi":
        flags = [*PI_ISOLATION, "--model", name, "--thinking", effort]
        if job.get("single"):
            if job["say"]:
                raise ValueError("Cannot deliver follow-ups in one-shot mode")
            return [binary or "pi", "-p", "--no-session", "--mode", "json", *flags, "--", job["prompt"]]
        return [binary or "pi", "--mode", "rpc", "--no-session", *flags]
    args = [binary or agent, "--json", "-m", name, "--effort", effort, "-p", job["prompt"]]
    for when, text in job["say"]:
        args += ["--say", f"{when}:{text}"]
    return args


def text_parts(items):
    return "".join(c.get("text", "") for c in items or [] if c.get("type") == "text")


def event(row: dict):
    """Map only the events needed by the fixture checks and response timings."""
    kind = row.get("type")
    msg = row.get("message") or {}
    if kind == "turn_start":
        return {"type": "s2_start"}
    if kind == "message_end" and msg.get("role") == "assistant":
        if msg.get("stopReason") == "error":
            return {"type": "agent", "kind": "error", "text": msg.get("errorMessage") or "model error"}
        if body := text_parts(msg.get("content")).strip():
            return {"type": "agent", "text": body}
    if kind == "tool_execution_start":
        name = row.get("toolName")
        args = row.get("args") or {}
        summary = args.get("command", "") if name == "bash" else f"{name} {json.dumps(args)}"
        return {"type": "tool_start", "id": row.get("toolCallId"), "name": name, "summary": summary}
    if kind == "tool_execution_end":
        body = text_parts((row.get("result") or {}).get("content"))
        return {
            "type": "tool_done",
            "id": row.get("toolCallId"),
            "status": "error" if row.get("isError") else "done",
            "content": body[-4000:],
        }
    return None


async def rpc(proc, job):
    start = time.monotonic()
    schedule = [(0, job["prompt"]), *job["say"]]
    sent = 0

    def emit(obj):
        print(json.dumps({"t": round(time.monotonic() - start, 3), **obj}), flush=True)

    async def send():
        nonlocal sent
        for offset, message in schedule:
            await asyncio.sleep(max(0, start + offset - time.monotonic()))
            sent += 1
            emit({"type": "user", "text": message})
            request = {"type": "prompt", "id": f"u{sent}", "message": message, "streamingBehavior": "steer"}
            proc.stdin.write((json.dumps(request) + "\n").encode())
            await proc.stdin.drain()

    writer = asyncio.create_task(send())
    try:
        ack = 0
        while line := await proc.stdout.readline():
            row = json.loads(line)
            if row.get("type") == "response" and row.get("command") == "prompt":
                if not row.get("success"):
                    raise RuntimeError(row.get("error") or "pi rejected a prompt")
                ack += 1
            elif row.get("type") == "agent_settled" and ack == sent == len(schedule):
                await writer
                return 0
            elif item := event(row):
                emit(item)
        raise RuntimeError("pi exited before settling")
    finally:
        writer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await writer


def gateway_environment(config: dict, agent: str, model: str, home: Path) -> dict[str, str]:
    """Use the disposable worker token for all three routes, keeping host credentials out of the worker."""
    if agent not in AGENTS or (config["agent"], config["model"]) != (agent, model):
        raise ValueError("Worker agent or generator does not match the metered attempt")
    token, port = config["token"], int(config["port"])
    if not re.fullmatch(r"[0-9a-f]{48}", token) or not 1 <= port <= 65535:
        raise ValueError("Invalid worker configuration")
    url = f"http://127.0.0.1:{port}"
    env = {
        **{k: os.environ[k] for k in WORKER_SETTINGS if k in os.environ},
        "HOME": str(home),
        "TMPDIR": str(home),
        "PYTHONNOUSERSITE": "1",
        "ANTHROPIC_BASE_URL": url + "/v1",
        "OPENROUTER_BASE_URL": url + "/v1",
        "OPENROUTER_API_KEY": token,
        "ANTHROPIC_API_KEY": token,
        "NO_COLOR": "1",
    }
    if agent == "pi":
        providers = {"anthropic": {"baseUrl": url}, "openrouter": {"baseUrl": url + "/v1"}}
        (home / "models.json").write_text(json.dumps({"providers": providers}))
        env.update(PI_CODING_AGENT_DIR=str(home), PI_SKIP_VERSION_CHECK="1")
    else:
        env.update(DREX_BASE_URL=url, DREX_API_KEY=token)
        env[f"{agent.upper()}_HOME"] = str(home)
        allow = f"{agent.upper()}_ALLOW"
        if os.environ.get(allow) == "swe-exec":  # Verified: the harness may run the test bridge unasked
            env[allow] = "swe-exec"
    return env


async def run(args, job, env=None):
    pi_rpc = args.agent == "pi" and not job.get("single")
    proc = await asyncio.create_subprocess_exec(
        *command(args.agent, args.model, job, args.binary),
        cwd=args.work,
        env=env,
        start_new_session=True,
        stdin=asyncio.subprocess.PIPE if pi_rpc else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE if pi_rpc else None,
        limit=1 << 26,
    )
    try:
        async with asyncio.timeout(job["timeout"]):
            return await rpc(proc, job) if pi_rpc else await proc.wait()
    except TimeoutError:
        return 124
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=AGENTS, help="Use --binary to choose the build")
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("work", type=Path)
    parser.add_argument("--binary", help="Absolute path to the installed agent")
    parser.add_argument("--gateway", type=Path, help="worker.json from bench/meter.py")
    args = parser.parse_args()
    request = json.load(sys.stdin)
    with contextlib.ExitStack() as stack:
        env = None
        if args.gateway:
            home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            env = gateway_environment(json.loads(args.gateway.read_text()), args.agent, args.model, home)
        began = time.monotonic()
        code = asyncio.run(run(args, request, env))
    print(f"Worker elapsed {time.monotonic() - began:.4f}s, exit {code}", file=sys.stderr)
    sys.exit(code)
