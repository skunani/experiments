"""Disk-backed cache for LLM responses.

Keys are SHA-256 of (model, prompt, structured input). Values are JSON-
serializable dicts. Eliminates repeat token spend on identical inputs (e.g.
re-running the same shopping list) and makes tests deterministic.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import diskcache

from src.config import CACHE_DIR

CACHE_DIR.mkdir(parents=True, exist_ok=True)
_cache = diskcache.Cache(str(CACHE_DIR / "llm"))


def make_key(*, model: str, prompt: str, payload: Any) -> str:
    """Build a stable hash key for an LLM call."""
    blob = json.dumps(
        {"model": model, "prompt": prompt, "payload": payload},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def get(key: str) -> Any | None:
    return _cache.get(key)


def put(key: str, value: Any) -> None:
    _cache.set(key, value)


def clear() -> None:
    _cache.clear()
