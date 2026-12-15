"""Normalize observed usage for the three measured routes without logging response content."""

import math
from collections.abc import Iterable
from dataclasses import dataclass

_FIELDS = {
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "prompt_tokens",
    "completion_tokens",
    "cache_creation",
    "prompt_tokens_details",
    "cost",
}


def observed(route: str, events: Iterable[dict]) -> dict:
    """Use decoded JSON responses or SSE data objects for one POST. Counts are cumulative."""
    usage = {}
    for event in events:
        source = event.get("message") or event
        if isinstance(source, dict) and (chunk := source.get("usage")):
            usage.update((k, v) for k, v in chunk.items() if k in _FIELDS and v is not None)
    read = written = 0
    if route == "ds":
        tokens = usage.get("prompt_tokens", 0)
        output = usage.get("completion_tokens", 0)
        if (tokens or output) and "cost" not in usage:
            raise ValueError("DeepSeek returned tokens without a charge field")
        details = usage.get("prompt_tokens_details", {})
        read = details.get("cached_tokens") or 0
        if details.get("cache_write_tokens"):
            raise ValueError("Unexpected separately billed cache writes on the DeepSeek route")
    elif route in ("drex", "sonnet"):
        tokens = usage.get("input_tokens", 0)
        output = usage.get("output_tokens", 0)
        if route == "sonnet":
            read = usage.get("cache_read_input_tokens", 0)
            written = usage.get("cache_creation_input_tokens", 0)
            if usage.get("cache_creation", {}).get("ephemeral_1h_input_tokens"):
                raise ValueError("The measured rate card only covers five-minute cache writes")
            tokens += read + written
    else:
        raise ValueError("Unknown route")
    return dict(
        input=tokens, output=output, cache_read=read, cache_write=written, reported_usd=float(usage.get("cost") or 0)
    )


@dataclass(frozen=True, slots=True)
class Receipt:
    """The subset of an OpenRouter generation receipt used to cross-check one model call."""

    attempt: int
    number: int
    input: int
    output: int
    cache_read: int
    usd: float

    def verify(self, request):
        if (
            (self.attempt, self.number) != (request.attempt, request.number)
            or request.route not in ("ds", "sonnet")
            or request.status != 200
            or min(self.input, self.output) <= 0
            or self.input != request.input
            or self.output != request.output
            or self.cache_read != request.cache_read
            or self.usd < 0
            or (self.usd == 0) != request.zero_charge
            or not math.isclose(request.usd, self.usd, abs_tol=1.1e-9, rel_tol=0)
        ):
            raise ValueError(f"Receipt differs from the ledger on attempt {self.attempt}, request {self.number}")
