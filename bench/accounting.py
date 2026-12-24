"""What a metered model request was and what it cost. Shared by the meter, the runners and the tests."""

import math
import re
from dataclasses import dataclass

DREX_USD_PER_MILLION = 0.035  # input only; the console bills no output
USAGE_FIELDS = {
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


@dataclass(frozen=True, slots=True)
class Request:
    """One model request: routing, usage and timing. No prompts, answers or provider IDs."""

    number: int
    body: int  # the first request with the same body: a retry repeats its number
    start_us: int  # from the attempt's first request
    duration_us: int
    status: int  # HTTP status, 0 for no response
    route: str  # drex, sonnet, ds
    backend: str  # the Drex model or the generator's provider, as the response names it
    effort: str
    questions: int  # decision questions in a Drex request
    input: int  # including cache reads and writes
    output: int
    cache_read: int
    cache_write: int
    reported_usd: float

    @property
    def usd(self) -> float:
        if self.route == "drex":
            return self.input * DREX_USD_PER_MILLION / 1e6
        if self.route == "ds" or self.reported_usd:
            return self.reported_usd
        # Sonnet's rate card, for a response that reports no charge: fresh input, cache read and write, output
        fresh = self.input - self.cache_read - self.cache_write
        return (2 * fresh + 0.1 * self.cache_read + 2.5 * self.cache_write + 10 * self.output) / 1e6

    def validate(self) -> None:
        if min(self.number, self.body) < 1 or self.body > self.number:
            raise ValueError("Invalid request identity")
        if self.route not in {"drex", "ds", "sonnet"} or self.effort not in {"", "low", "medium", "high"}:
            raise ValueError("Unexpected model route or reasoning effort")
        if self.status != 0 and not 100 <= self.status < 600:
            raise ValueError("Invalid HTTP status")
        if not re.fullmatch(r"[A-Za-z0-9 ._/-]{0,50}", self.backend):
            raise ValueError("Invalid backend name")
        numbers = (self.start_us, self.duration_us, self.questions, self.input, self.output)
        if min(*numbers, self.cache_read, self.cache_write) < 0 or self.cache_read + self.cache_write > self.input:
            raise ValueError("Invalid usage")
        if not math.isfinite(self.reported_usd) or self.reported_usd < 0:
            raise ValueError("Invalid charge")


def usage_of(route: str, usage: dict) -> dict:
    """Cumulative usage of one response, in the same fields for the three routes."""
    usage = {k: v for k, v in usage.items() if k in USAGE_FIELDS and v is not None}
    read = written = 0
    if route == "ds":
        tokens, output = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        if (tokens or output) and "cost" not in usage:
            raise ValueError("DeepSeek returned tokens without a charge field")
        details = usage.get("prompt_tokens_details") or {}
        read = details.get("cached_tokens") or 0
        if details.get("cache_write_tokens"):
            raise ValueError("Unexpected separately billed cache writes on the DeepSeek route")
    elif route in ("drex", "sonnet"):
        tokens, output = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        if route == "sonnet":
            read = usage.get("cache_read_input_tokens", 0)
            written = usage.get("cache_creation_input_tokens", 0)
            if (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"):
                raise ValueError("The rate card only covers five-minute cache writes")
            tokens += read + written
    else:
        raise ValueError("Unknown route")
    return dict(
        input=tokens, output=output, cache_read=read, cache_write=written, reported_usd=float(usage.get("cost") or 0)
    )


def effort(data: dict) -> str:
    # pi holds the prefix steady and puts the active effort in a trailing system message.
    for message in reversed(data.get("messages") or []):
        if (
            isinstance(message, dict)
            and message.get("role") == "system"
            and (level := (message.get("output_config") or {}).get("effort"))
        ):
            return level
    for field in ("reasoning_effort", "reasoning", "output_config"):
        setting = data.get(field)
        if isinstance(setting, str):
            return setting
        if isinstance(setting, dict) and setting.get("effort"):
            return setting["effort"]
    return ""


def read(row: dict[str, str]) -> Request:
    """A row of requests.csv."""
    text, money = ("route", "backend", "effort"), ("reported_usd",)
    return Request(**{k: v if k in text else float(v) if k in money else int(v) for k, v in row.items()})
