"""Thin wrapper around the GitHub Models endpoint (OpenAI-compatible)."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from openai import OpenAI

from src import config
from src.llm import cache as llm_cache


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    """Return a singleton OpenAI client pointed at GitHub Models."""
    token = config.require_llm_token()
    return OpenAI(base_url=config.GH_MODELS_ENDPOINT, api_key=token)


def chat_json(
    *,
    system: str,
    user: str,
    payload_for_cache: Any | None = None,
    model: str | None = None,
    temperature: float = 0.0,
    client: OpenAI | None = None,
) -> dict:
    """Call the chat endpoint expecting a strict-JSON object response.

    The pair (system, user) doubles as the cache prompt; ``payload_for_cache``
    is used to disambiguate calls that share a prompt template but differ in
    the embedded data (e.g. different shopping lists).
    """
    model = model or config.GH_MODELS_MODEL
    cache_key = llm_cache.make_key(
        model=model,
        prompt=f"{system}\n---\n{user}",
        payload=payload_for_cache,
    )
    hit = llm_cache.get(cache_key)
    if hit is not None:
        return hit

    api = client or get_client()
    completion = api.chat.completions.create(
        model=model,
        temperature=temperature,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    raw = completion.choices[0].message.content or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LLM returned non-JSON response: {raw!r}") from exc

    llm_cache.put(cache_key, parsed)
    return parsed
