"""Per-request model knobs: sampling, reasoning effort levels and provider quirks (from intern's profiles)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, JsonValue


class Sampling(BaseModel):
    temperature: float | None = None
    top_p: float | None = None


class Compat(BaseModel):
    """Provider quirks, as flags rather than branches in the adapter."""

    stream: bool = True
    stream_usage: bool = True
    max_tokens_field: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    send_tool_choice: bool = True
    parallel_tool_calls: bool | None = None
    think_tags: bool = Field(default=True, description="Route <think>...</think> in content to reasoning.")
    text_tool_calls: bool | None = Field(
        default=None,
        description="Accept standalone <tool_call> replies. By default require an explicit tool finish reason.",
    )
    extra_body: dict[str, JsonValue] = Field(default_factory=dict)


EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
