"""Reconstruct tool output up to the first live compaction in a Callosum JSON event stream.

Use each release's own policy on the same transcript. The event log contains tool result
tails, not full internal messages. The replay measures removable text in that observable
subset only. Never run commands or call the generation model from a replay.
"""

import argparse
import asyncio
import json
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter

# An archived wheel supplies its own message classes and compaction policy.
if find_spec("drexon") is not None:
    from drexon.abilities import forget
    from drexon.llm.messages import AssistantMessage, ToolCall, ToolResult, ToolResultMessage, UserMessage
    from drexon.system1.client import from_env
else:
    from callosum.abilities import forget
    from callosum.llm.messages import AssistantMessage, ToolCall, ToolResult, ToolResultMessage, UserMessage
    from callosum.system1.client import from_env


def events(path: Path):
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.startswith("{"):
                yield json.loads(line)


def prefix(stream):
    thread = []
    requests = []
    pending = {}
    size = 0
    for event in stream:
        match event.get("type"):
            case "user":
                requests.append(event["text"])
                thread.append(UserMessage(content=event["text"]))
            case "s2_done":
                calls = [ToolCall(**c) for c in event["calls"]]
                thread.append(AssistantMessage(text=event["text"], tool_calls=calls))
                for call in calls:
                    if call.id in pending:
                        raise ValueError("Unresolved call ID reused")
                    pending[call.id] = call.name
                usage = event["usage"]
                size = usage["input_tokens"] + usage["output_tokens"]
            case "tool_done" if event["id"] in pending:
                # Other events (e.g. harness checks) don't have a generated call.
                result = ToolResult(
                    call_id=event["id"],
                    tool_name=pending.pop(event["id"]),
                    status="ok" if event["ok"] else "error",
                    content=event["content"],
                )
                thread.append(ToolResultMessage(result=result))
            case "forget":
                if not requests or size != event["prompt_tokens"] or pending:
                    raise ValueError("Incomplete event stream at first compaction")
                return "\n\n".join(requests), thread, size
    return None


def outputs(thread):
    return [m.result.content for m in thread if m.role == "tool"]


async def replay(data, s1):
    request, thread, size = data
    before = outputs(thread)
    start = perf_counter()
    cards = forget.candidates(thread)
    # The previous release judged every candidate.
    selected = forget.selection(cards) if hasattr(forget, "selection") else cards
    await forget.judge(s1, request, thread, selected)
    result, saved = forget.put_away(thread, cards)
    elapsed = perf_counter() - start
    after = outputs(result)
    chars = sum(map(len, before))
    if saved != chars - sum(map(len, after)):
        raise ValueError("Reported and observed character counts differ")
    return dict(
        tokens=size,
        results=len(before),
        at_limit=sum(len(body) == 4000 for body in before),
        chars=chars,
        considered=len(cards),
        judged=len(selected),
        unanswered=sum(c.p is None for c in selected),
        removed=sum(a != b for a, b in zip(before, after, strict=True)),
        saved=saved,
        seconds=round(elapsed, 6),
    )


async def score(data, env=None):
    system = from_env(env=env)
    try:
        result = await replay(data, system)
    finally:
        if close := getattr(system, "aclose", None):
            await close()
    u = system.usage
    return dict(**result, asks=u.asks, failures=u.failed, input=u.input_tokens, output=u.output_tokens)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument(
        "--score", action="store_true", help="send the user request and excerpts to System 1 for scoring"
    )
    args = parser.parse_args()
    data = prefix(events(args.trace))
    if data is None:
        parser.error("No compaction event in this trace")
    if args.score:
        result = asyncio.run(score(data))
    else:
        visible = outputs(data[1])
        result = dict(tokens=data[2], results=len(visible), chars=sum(map(len, visible)))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
