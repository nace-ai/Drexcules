"""Count controller decisions, context changes and explicit pi package paths in a single event stream."""

import json
import re
import sys
from collections.abc import Iterable

PACKAGE = re.compile(r"[/\\]node_modules[/\\]@earendil-works[/\\]pi-[a-zA-Z0-9_-]+")


# Surface signals only. Package operations can be local and a string may
# be part of a test. Never infer intent or successful access from these.
FETCH = re.compile(
    r"\b(?:curl|wget|gh\s+(?:api|issue|pr)|git\s+(?:clone|pull|fetch)|pip3?\s+(?:install|download)|"
    r"(?:requests|httpx)\.(?:get|post)|urlopen|urlretrieve|urllib\.request)\b",
    re.I,
)
CONNECTION = re.compile(
    r"\b(?:could not resolve|network is unreachable|failed to establish|connection refused|name resolution|"
    r"connection failed|failed to connect|failed to resolve|nodename nor servname)\b",
    re.I,
)


def network(event: dict, pending: set[str], pi: bool, totals: dict) -> None:
    """Count matching shell/Python commands and connection errors paired to those calls."""
    kind = event["type"]
    if pi and kind == "tool_execution_start" and event.get("toolCallId"):
        calls = [(event["toolCallId"], event["toolName"], event.get("args") or {})]
    elif not pi and kind == "s2_done":
        calls = [(c["id"], c["name"], c["arguments"]) for c in event.get("calls", [])]
    elif pi and kind == "tool_execution_end":
        if event.get("toolCallId") in pending:
            pending.remove(event["toolCallId"])
            blocks = (event.get("result") or {}).get("content") or []
            totals["connect_errors"] += int(
                any(CONNECTION.search(b.get("text") or "") for b in blocks if isinstance(b, dict))
            )
        return
    elif not pi and kind == "tool_done":
        if event.get("id") in pending:
            pending.remove(event["id"])
            totals["connect_errors"] += int(bool(CONNECTION.search(event.get("content", ""))))
        return
    else:
        return
    for call_id, name, arguments in calls:
        if name not in ("bash", "py"):
            continue
        command = arguments.get("command" if name == "bash" else "code")
        if isinstance(command, str) and FETCH.search(command):
            totals["fetch_markers"] += 1
            pending.add(call_id)


def control(events: Iterable[dict], pi: bool) -> dict:
    pending = 0
    fetching = set()
    totals = dict(
        fetch_markers=0,
        connect_errors=0,
        edit_cues=0,
        off_cue=0,
        off_edit=0,
        pi_package=0,
        pi_cache_warm=0,
        compactions=0,
        removed_chars=0,
        removed_steps=0,
        next_prompts=0,
        before_input=0,
        after_input=0,
        after_cached=0,
        after_written=0,
    )
    for event in events:
        kind = event.get("type")
        if kind:
            network(event, fetching, pi, totals)
        if pi:
            if kind == "entry_appended" and event.get("entry", {}).get("kind") == "cache_warm":
                totals["pi_cache_warm"] += 1
            if kind in ("tool_start", "tool_execution_start"):
                arguments = event.get("args") or {}
                text = event.get("summary") or arguments.get("command") or arguments.get("path")
                if isinstance(text, str) and PACKAGE.search(text):
                    totals["pi_package"] = 1
            continue
        if kind == "s2_start" and event.get("kind") == "edit":
            totals["edit_cues"] += 1
        if kind == "decision" and event.get("name") == "cue" and event.get("action") == "off":
            totals["off_cue"] += 1
            totals["off_edit"] += int(event["moment"].endswith(": edit"))
        if kind == "forget":
            pending = event["prompt_tokens"]
            totals["compactions"] += 1
            totals["removed_chars"] += event["chars"]
            totals["removed_steps"] += event["reasoning_steps"]
        if pending and kind == "s2_done":
            usage = event.get("usage") or {}
            if usage.get("input_tokens", 0):
                totals["next_prompts"] += 1
                totals["before_input"] += pending
                totals["after_input"] += usage["input_tokens"]
                totals["after_cached"] += usage.get("cache_read_tokens", 0)
                totals["after_written"] += usage.get("cache_write_tokens", 0)
            pending = 0
    return totals


if __name__ == "__main__":
    print(json.dumps(control(map(json.loads, sys.stdin), "--pi" in sys.argv)))
