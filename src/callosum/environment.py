"""Keep provider keys with the clients, out of project commands and local helpers."""

from __future__ import annotations

import os

from callosum.llm.registry import PROVIDERS

CREDENTIALS = {"DREX_API_KEY", "NACE_API_KEY", "TAVILY_API_KEY"} | {
    spec.api_key_env for spec in PROVIDERS.values() if spec.api_key_env
}


def process_env() -> dict[str, str]:
    """Retain project configuration. A user can explicitly share named keys with a project."""
    share = {key.strip() for key in os.getenv("CALLOSUM_PASS_ENV", "").split(",")}
    hidden = CREDENTIALS - share
    return {name: value for name, value in os.environ.items() if name not in hidden}
