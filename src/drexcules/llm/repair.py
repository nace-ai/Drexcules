"""Repairs for what small models get wrong on the wire: malformed tool arguments, tool calls written
as text, and reasoning inlined in content between think tags."""

from __future__ import annotations

import contextlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass

from drexcules.llm.messages import JsonObject

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
_TRAILING = re.compile(r",\s*[}\]]")
_PY_LITERALS = {"True": "true", "False": "false", "None": "null"}


def _fix_outside_strings(text: str) -> str:
    """Drop trailing commas and turn Python literals into JSON ones, never touching string contents."""
    out: list[str] = []
    i, in_string = 0, False
    while i < len(text):
        char = text[i]
        if in_string:
            out.append(char)
            if char == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 1
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
            out.append(char)
        elif char == ",":
            if not _TRAILING.match(text, i):
                out.append(char)
        else:
            literal = next((lit for lit in _PY_LITERALS if text.startswith(lit, i)), None)
            boundary = literal and not (i and (text[i - 1].isalnum() or text[i - 1] == "_"))
            if literal and boundary:
                out.append(_PY_LITERALS[literal])
                i += len(literal)
                continue
            out.append(char)
        i += 1
    return "".join(out)


def _candidates(text: str) -> Iterator[str]:
    # The usual case is already valid JSON, often with a large source file in it.
    yield text
    found = [text]
    fenced = _FENCE.match(text)
    if fenced:
        yield fenced.group(1)
        found.append(fenced.group(1))
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end and (block := text[start : end + 1]) not in found:
        yield block
        found.append(block)
    for candidate in found:
        repaired = _fix_outside_strings(candidate)
        if repaired != candidate:
            yield repaired


# Providers can encode whole files as strings, but tool argument *structures* are shallow.
# json.loads accepts different nesting depths across interpreters. Bound what we pass into
# recursive schema validation and session serialization independently of the decoder.
_MAX_ARGUMENT_DEPTH = 64


def _too_deep(value: object, depth: int = 0) -> bool:
    if not isinstance(value, dict | list):
        return False
    if depth >= _MAX_ARGUMENT_DEPTH:
        return True
    children = value.values() if isinstance(value, dict) else value
    return any(_too_deep(child, depth + 1) for child in children)


def parse_arguments(raw: str) -> tuple[JsonObject | None, str | None]:
    """Parse tool-call arguments, repairing common damage. Returns (arguments, error)."""
    text = raw.strip()
    if not text:
        return {}, None
    first_error = ""
    for candidate in _candidates(text):
        try:
            value = json.loads(candidate)
        except (ValueError, RecursionError) as e:
            first_error = first_error or str(e)
            continue
        if isinstance(value, str):
            with contextlib.suppress(ValueError, RecursionError):
                value = json.loads(value)
        if isinstance(value, dict):
            if _too_deep(value):
                return None, f"arguments exceed {_MAX_ARGUMENT_DEPTH} levels of nesting"
            return value, None  # pyright: ignore[reportUnknownVariableType]
        return None, f"arguments must be a JSON object, got {type(value).__name__}"
    return None, f"arguments are not valid JSON ({first_error})"


@dataclass
class TextToolCall:
    name: str
    arguments: JsonObject | None
    raw: str
    error: str | None


_OPEN, _CLOSE = "<tool_call>", "</tool_call>"
_XML_FUNCTION = re.compile(r"<function=([\w.\-]+)>(.*?)</function>", re.DOTALL)
_XML_PARAMETER = re.compile(r"<parameter=([\w.\-]+)>\n?(.*?)\n?</parameter>", re.DOTALL)


def _parse_block(block: str) -> TextToolCall | None:
    xml = _XML_FUNCTION.fullmatch(block)
    if xml:
        # Values stay strings; each tool's schema coerces them (e.g. "30" to an int) when it parses.
        params: JsonObject = dict(_XML_PARAMETER.findall(xml.group(2)))
        return TextToolCall(name=xml.group(1), arguments=params, raw=block, error=None)
    if not block.startswith("{"):
        return None
    payload, error = parse_arguments(block)
    if payload is None:
        return TextToolCall(name="", arguments=None, raw=block, error=error)
    name = payload.get("name")
    if not isinstance(name, str):
        return None
    arguments = payload.get("arguments", payload.get("parameters", {}))
    if isinstance(arguments, str):
        parsed, error = parse_arguments(arguments)
        return TextToolCall(name=name, arguments=parsed, raw=block, error=error)
    if not isinstance(arguments, dict):
        return TextToolCall(name=name, arguments=None, raw=block, error="arguments must be a JSON object")
    return TextToolCall(name=name, arguments=arguments, raw=block, error=None)  # pyright: ignore[reportUnknownArgumentType]


def extract_text_tool_calls(text: str) -> tuple[str, list[TextToolCall]]:
    """Recover complete, standalone envelopes only. Keep examples and mixed replies intact."""
    body = text.strip()
    calls: list[TextToolCall] = []
    pos = 0
    while body.startswith(_OPEN, pos):
        begin = pos + len(_OPEN)
        end = body.find(_CLOSE, begin)
        if end < 0:
            return text, []
        block = body[begin:end].strip()
        if _OPEN in block or not (call := _parse_block(block)):
            return text, []
        calls.append(call)
        pos = end + len(_CLOSE)
        while pos < len(body) and body[pos].isspace():
            pos += 1
    return ("", calls) if calls and pos == len(body) else (text, [])


class ThinkSplitter:
    """Routes streamed content between `<think>` and `</think>` to reasoning, across chunk boundaries."""

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self) -> None:
        self._buffer = ""
        self._thinking = False

    def feed(self, chunk: str) -> list[tuple[bool, str]]:
        """Returns (is_reasoning, text) pieces that are safe to emit now."""
        self._buffer += chunk
        pieces: list[tuple[bool, str]] = []
        while True:
            tag = self.CLOSE if self._thinking else self.OPEN
            index = self._buffer.find(tag)
            if index >= 0:
                if index:
                    pieces.append((self._thinking, self._buffer[:index]))
                self._buffer = self._buffer[index + len(tag) :]
                self._thinking = not self._thinking
                continue
            keep = _partial_suffix(self._buffer, tag)
            emit = self._buffer[: len(self._buffer) - keep]
            if emit:
                pieces.append((self._thinking, emit))
            self._buffer = self._buffer[len(emit) :]
            return pieces

    def finish(self) -> list[tuple[bool, str]]:
        rest, self._buffer = self._buffer, ""
        return [(self._thinking, rest)] if rest else []


def _partial_suffix(text: str, tag: str) -> int:
    """Length of the longest suffix of `text` that is a proper prefix of `tag`."""
    for size in range(min(len(tag) - 1, len(text)), 0, -1):
        if text.endswith(tag[:size]):
            return size
    return 0


def split_unopened_think(text: str) -> tuple[str | None, str]:
    """Some chat templates open the think block in the prompt, so the reply has only `</think>`."""
    head, sep, tail = text.partition(ThinkSplitter.CLOSE)
    if not sep:
        return None, text
    return head.strip() or None, tail.lstrip()
