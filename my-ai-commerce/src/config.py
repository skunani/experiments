"""Configuration loaded from environment / .env at the project root."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = PROJECT_ROOT / "profiles"
REPORTS_DIR = PROJECT_ROOT / "reports"
CACHE_DIR = PROJECT_ROOT / ".cache"

load_dotenv(PROJECT_ROOT / ".env")


def _env(key: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(key, default)
    if required and not value:
        raise RuntimeError(
            f"Missing required environment variable {key!r}. "
            f"Copy .env.example to .env and fill it in."
        )
    return value or ""


def _bool(key: str, default: bool = False) -> bool:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "y", "on"}


def _float(key: str, default: float | None = None) -> float | None:
    raw = os.environ.get(key, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid float for {key}={raw!r}") from exc


# --- LLM ---------------------------------------------------------------------
GITHUB_TOKEN: str = _env("GITHUB_TOKEN")
GH_MODELS_ENDPOINT: str = _env("GH_MODELS_ENDPOINT", "https://models.github.ai/inference")
GH_MODELS_MODEL: str = _env("GH_MODELS_MODEL", "openai/gpt-4o-mini")

# --- Delivery location -------------------------------------------------------
DELIVERY_PINCODE: str = _env("DELIVERY_PINCODE", "560001")
DELIVERY_LAT: float | None = _float("DELIVERY_LAT", 12.9716)
DELIVERY_LNG: float | None = _float("DELIVERY_LNG", 77.5946)

# --- Browser -----------------------------------------------------------------
HEADLESS: bool = _bool("HEADLESS", False)
BIGBASKET_PROXY: str = _env("BIGBASKET_PROXY")
BROWSER_CHANNEL: str = _env("BROWSER_CHANNEL")

# --- Run options -------------------------------------------------------------
SKIP_PORTALS: list[str] = [
    p.strip().lower() for p in _env("SKIP_PORTALS", "").split(",") if p.strip()
]


def ensure_dirs() -> None:
    """Create runtime directories (idempotent)."""
    for path in (PROFILES_DIR, REPORTS_DIR, CACHE_DIR):
        path.mkdir(parents=True, exist_ok=True)


def require_llm_token() -> str:
    """Raise a friendly error if the LLM token is missing."""
    if not GITHUB_TOKEN:
        raise RuntimeError(
            "GITHUB_TOKEN is not set. Get a token with `gh auth token` "
            "(needs the `models:read` scope) and put it in .env"
        )
    return GITHUB_TOKEN
