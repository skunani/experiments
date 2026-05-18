"""LLM-driven parser: free-text shopping list → list[ShoppingItem]."""

from __future__ import annotations

from typing import Any, Callable

from src.llm.client import chat_json
from src.models import ShoppingItem

SYSTEM_PROMPT = """\
You are a structured-data extractor for an Indian grocery shopping list.
Convert the user's free-text list into a JSON object of the shape:

{"items": [
  {"raw": "<exact original snippet>",
   "name": "<canonical lowercase singular product name>",
   "quantity": <number>,
   "unit": "<one of: L, ml, kg, g, pcs, pack, dozen>",
   "notes": "<optional brand/variant/preference, or null>"}
]}

Rules:
- Use Indian context: "atta" (not "wheat flour"), "dahi" (not "yogurt"),
  "paneer", "ghee", "maida", "moong dal", etc.
- Convert "1 dozen eggs" → quantity=12, unit="pcs". A bare number with no
  unit for countable items (eggs, bananas) → unit="pcs".
- Pull brand/variant hints into `notes`, NOT into `name`. e.g. "amul toned
  milk 1L" → name="milk", notes="amul, toned".
- Preserve the exact original snippet in `raw` so the user can trace back.
- If the user gives a vague item like "veggies", emit it as a single item
  with name="vegetables" and notes describing the ambiguity.
- Do not invent items the user did not mention.
- Output strict JSON only — no prose, no markdown fences.
"""

USER_TEMPLATE = "Shopping list:\n{text}"


def parse_shopping_list(
    text: str,
    *,
    llm: Callable[..., dict[str, Any]] = chat_json,
) -> list[ShoppingItem]:
    """Parse a free-text shopping list into structured items.

    Pass ``llm`` to inject a fake for unit tests.
    """
    text = text.strip()
    if not text:
        return []

    raw = llm(
        system=SYSTEM_PROMPT,
        user=USER_TEMPLATE.format(text=text),
        payload_for_cache={"text": text},
    )
    items_data = raw.get("items") or []
    if not isinstance(items_data, list):
        raise RuntimeError(f"LLM returned non-list 'items': {items_data!r}")

    return [ShoppingItem(**item) for item in items_data]
