"""The models /system2 and /system1 offer: what every provider the session can reach lists, as intern's catalog does.

System 2: each provider of `registry.PROVIDERS` whose key is set, or that needs none (a local server), is asked for
`GET {base_url}/models`, all at once; what answers in time is kept, only models that chat. System 1: the console's
decision models (`GET {console}/models` with its key; retired ones left out) and OpenRouter's decisions API
(`/models?output_modalities=decisions`, the models that answer typed questions), as `decisions:<model>`. A listing is
kept for CACHE_TTL_S. Each model comes with a note: its display name where that says more than its id, or what a
console alias points to.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from drexcules.llm.registry import PROVIDERS, ConfigError, Endpoint, resolve_endpoint
from drexcules.names import USER_AGENT
from drexcules.system1.client import console_url

TIMEOUT_S = 5.0
CACHE_TTL_S = 600.0
DECISIONS = "decisions:"
ANTHROPIC_VERSION = "2023-06-01"

Listed = list[tuple[str, str]]  # (model, note)
_cache: dict[tuple[str, int], tuple[float, Listed]] = {}

# Intern's filter (`models/catalog.py`): listing types and id words of models that do not chat.
NON_LANGUAGE_TYPES = frozenset({"embedding", "image", "video", "audio", "tts", "transcribe", "moderation", "rerank"})
NON_LANGUAGE_WORDS = frozenset(
    {
        *("embed", "embedding", "embeddings", "bge", "e5", "gte", "rerank", "reranker"),
        *("tts", "speech", "whisper", "transcribe", "audio", "realtime"),
        *("image", "dall", "diffusion", "flux", "sdxl", "sora"),
        *("moderation", "guard", "babbage", "davinci"),
    }
)
CHAT_COMPLETIONS_ONLY = frozenset({"search"})  # OpenAI's, which its Responses API refuses


def chats(model_id: str, item: dict[str, Any]) -> bool:
    """Whether a listing's entry is a model System 2 can work with: what the listing says where it says (chat, and
    tool calls), else no word of its id names an embedding, speech, image or moderation model."""
    for kind in (item.get("type"), item.get("kind")):
        if isinstance(kind, str) and kind.lower().removesuffix("_model") in NON_LANGUAGE_TYPES:
            return False
    if isinstance(params := item.get("supported_parameters"), list) and "tools" not in params:
        return False  # OpenRouter's: System 2 works through tool calls
    architecture = item.get("architecture")
    if isinstance(architecture, dict) and isinstance(outputs := architecture.get("output_modalities"), list):
        return "text" in outputs
    if isinstance(supports := item.get("supports_chat"), bool):
        return supports
    return NON_LANGUAGE_WORDS.isdisjoint(re.split(r"[^a-z0-9]+", model_id.lower()))


def _items(body: Any, key: str) -> list[dict[str, Any]]:
    items = body.get(key) if isinstance(body, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _named(model_id: str, item: dict[str, Any]) -> str:
    name = str(item.get("display_name") or item.get("name") or "")
    return "" if name.casefold() in (model_id.casefold(), model_id.rpartition("/")[2].casefold()) else name


def _provider(endpoint: Endpoint, body: Any) -> Listed:
    out: Listed = []
    for item in _items(body, "data"):
        mid = item.get("id")
        if not isinstance(mid, str) or not mid or not chats(mid, item):
            continue
        if endpoint.api == "responses" and not CHAT_COMPLETIONS_ONLY.isdisjoint(re.split(r"[^a-z0-9]+", mid.lower())):
            continue
        out.append((f"{endpoint.provider}/{mid}", _named(mid, item)))
    return out


def _console(body: Any) -> Listed:
    out: Listed = []
    for item in _items(body, "models"):
        name, description = item.get("name"), str(item.get("description") or "")
        if isinstance(name, str) and name and not description.startswith("Retired"):
            out.append((name, f"= {item['alias_for']}" if item.get("alias_for") else ""))
    return out


def _decisions(body: Any) -> Listed:
    return [
        (f"{DECISIONS}{item['id']}", _named(item["id"], item))
        for item in _items(body, "data")
        if isinstance(item.get("id"), str) and item["id"]
    ]


async def _get(
    url: str, headers: Mapping[str, str], params: Mapping[str, str], parse: Callable[[Any], Listed]
) -> Listed:
    # OpenRouter lists decisions and chat models at the same URL. Avoid mixing those responses
    # (or two accounts), without retaining the access key in the cache.
    key = (url, hash((tuple(sorted(params.items())), tuple(sorted(headers.items())))))
    if (kept := _cache.get(key)) is not None and time.monotonic() - kept[0] < CACHE_TTL_S:
        return kept[1]
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S, headers=dict(headers)) as client:
            response = await client.get(url, params=dict(params))
            response.raise_for_status()
            listed = parse(response.json())
    except (httpx.HTTPError, ValueError):  # down, refused, not running (a local server): nothing from it
        return []
    _cache[key] = (time.monotonic(), listed)
    return listed


async def system2_models(env: Mapping[str, str]) -> Listed:
    jobs = []
    for name in PROVIDERS:
        try:
            endpoint = resolve_endpoint(f"{name}/-", env)  # the model is a placeholder: the URL and key are wanted
        except ConfigError:
            continue  # no key for it
        key = endpoint.api_key.get_secret_value() if endpoint.api_key else None
        if endpoint.api == "anthropic":
            headers = {"x-api-key": key or "", "anthropic-version": ANTHROPIC_VERSION}
            params = {"limit": "1000"}  # it lists 20 a page otherwise
        else:
            headers, params = ({"Authorization": f"Bearer {key}"} if key else {}), {}
        jobs.append(_get(f"{endpoint.base_url}/models", headers, params, lambda b, e=endpoint: _provider(e, b)))
    return [m for listed in await asyncio.gather(*jobs) for m in listed]


async def system1_models(env: Mapping[str, str]) -> Listed:
    async def none() -> Listed:
        return []

    console_key = env.get("DREX_API_KEY") or env.get("NACE_API_KEY")
    router_key = env.get("OPENROUTER_API_KEY")
    console, decisions = await asyncio.gather(
        _get(
            f"{console_url(env)}/models",
            {"Authorization": f"Bearer {console_key}", "User-Agent": USER_AGENT, "X-Nace-Client": USER_AGENT},
            {},
            _console,
        )
        if console_key
        else none(),
        _get(
            "https://openrouter.ai/api/v1/models",
            {"Authorization": f"Bearer {router_key}"},
            {"output_modalities": "decisions"},
            _decisions,
        )
        if router_key
        else none(),
    )
    return [*console, *decisions]


async def listings(env: Mapping[str, str] | None = None) -> tuple[Listed, Listed]:
    """System 2's models and System 1's, from what each source lists now."""
    env = os.environ if env is None else env
    return await asyncio.gather(system2_models(env), system1_models(env))
