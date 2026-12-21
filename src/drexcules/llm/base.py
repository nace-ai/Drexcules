"""The Provider protocol every System 2 model goes through."""

from __future__ import annotations

import base64
import json
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, Field, JsonValue

from drexcules.llm.messages import AssistantMessage, ImagePart, Message, Usage
from drexcules.llm.profile import Compat, Sampling


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, JsonValue]


class ProviderRequest(BaseModel):
    """One model call. Hooks may change sampling, reasoning effort and the output cap before it is sent."""

    model: str
    messages: list[Message]
    tools: list[ToolSpec] = Field(default_factory=list)
    max_output_tokens: int
    sampling: Sampling = Field(default_factory=Sampling)
    reasoning_effort: str | None = None
    reasoning_replay: bool = False
    compat: Compat = Field(default_factory=Compat)
    session_id: str | None = None


class TextChunk(BaseModel):
    kind: Literal["text"] = "text"
    text: str


class ReasoningChunk(BaseModel):
    kind: Literal["reasoning"] = "reasoning"
    text: str


class Completed(BaseModel):
    kind: Literal["completed"] = "completed"
    message: AssistantMessage


class Billed(BaseModel):
    """What the request has cost so far, as soon as the provider says (its input): a generation cancelled before
    `Completed` is still billed for it."""

    kind: Literal["billed"] = "billed"
    usage: Usage


StreamItem = TextChunk | ReasoningChunk | Billed | Completed


# Network failures worth a retry. OSError covers what httpx lets through unwrapped, such as an
# ssl.SSLError ("bad record mac") or a connection reset while reading the stream.
TRANSIENT_ERRORS: tuple[type[Exception], ...] = (httpx.TransportError, OSError)


class ProviderError(Exception):
    def __init__(
        self, message: str, *, status: int | None = None, retryable: bool = False, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable
        self.retry_after = retry_after


RETRYABLE_STATUS = frozenset({408, 409, 425, 429, 500, 502, 503, 504, 529})
MAX_RETRY_AFTER_S = 60.0


def retry_after(value: str | None) -> float | None:
    """Parse delay seconds or the date when the server expects to be available."""
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                return None
            seconds = max(0.0, when.timestamp() - time.time())
        except (OSError, ValueError, OverflowError, TypeError):
            return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _redact(detail: str, headers: dict[str, str]) -> str:
    for name, value in headers.items():
        if name.lower() in {"authorization", "x-api-key"} and (secret := value.removeprefix("Bearer ")):
            detail = detail.replace(secret, "[redacted]")
    return detail


def decode_object(raw: str | bytes, provider: str) -> dict[str, Any]:
    """All three APIs use JSON objects. Keep unexpected data out of the thread."""
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ProviderError(f"Invalid JSON from {provider}: {error}") from error
    if not isinstance(data, dict):
        raise ProviderError(f"Expected a JSON object from {provider}, got {type(data).__name__}")
    return data


@asynccontextmanager
async def post(
    provider: str, url: str, body: dict[str, Any], headers: dict[str, str], transport: httpx.AsyncBaseTransport | None
) -> AsyncIterator[httpx.Response]:
    """Send once. System2 counts this attempt and owns the only retry budget."""
    timeout = httpx.Timeout(connect=15.0, read=300.0, write=60.0, pool=15.0)
    try:
        async with (
            httpx.AsyncClient(timeout=timeout, transport=transport) as client,
            client.stream("POST", url, json=body, headers=headers) as response,
        ):
            if not response.is_success:
                code = response.status_code
                delay = retry_after(response.headers.get("retry-after"))
                detail = ""
                # Some gateways send entire HTML pages. Read just enough to cover a
                # credential that straddles the end of the displayed error excerpt.
                limit = 500 + max(map(len, headers.values()), default=0)
                async for chunk in response.aiter_text():
                    detail += chunk[:limit]
                    if len(detail) >= limit:
                        break
                reason = f"HTTP {code} from {provider}: {_redact(detail, headers)[:500]}"
                retry = code in RETRYABLE_STATUS
                if retry and delay is not None and delay > MAX_RETRY_AFTER_S:
                    retry = False
                    reason += f" (retry after {math.ceil(delay)}s)"
                raise ProviderError(reason, status=code, retryable=retry, retry_after=delay)
            yield response
    except ProviderError as error:
        # A streaming gateway can echo the credential even after a successful HTTP status.
        detail = _redact(str(error), headers)[:1024]
        if detail == str(error):
            raise
        raise ProviderError(
            detail, status=error.status, retryable=error.retryable, retry_after=error.retry_after
        ) from None
    except TRANSIENT_ERRORS as error:
        detail = _redact(str(error), headers)[:500]
        raise ProviderError(f"{type(error).__name__} from {provider}: {detail}", retryable=True) from None
    except (httpx.DecodingError, UnicodeDecodeError) as error:
        raise ProviderError(f"Invalid response from {provider}: {type(error).__name__}") from error


class Provider(Protocol):
    """Streams one reply. The last item is always `Completed`; failures raise `ProviderError`."""

    def stream(self, request: ProviderRequest) -> AsyncIterator[StreamItem]: ...


async def sse_lines(response: httpx.Response) -> AsyncIterator[str]:
    """Split a server-sent event stream on newlines only. httpx's `aiter_lines` also splits on U+2028
    and U+0085, which can appear raw inside a JSON data line."""
    buffer = ""
    async for text in response.aiter_text():
        buffer += text
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            yield line.rstrip("\r")
    if buffer:
        yield buffer.rstrip("\r")


def image_base64(image: ImagePart) -> str | None:
    """A stored image as base64, or None when the file is gone (a resumed session whose spill directory
    was cleared): providers then say so in text instead of failing the request."""
    try:
        return base64.b64encode(Path(image.path).read_bytes()).decode()
    except OSError:
        return None


def missing_image_note(image: ImagePart) -> str:
    return f"[{image.source}: the image file is no longer available]"
