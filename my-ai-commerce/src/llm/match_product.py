"""LLM-driven matcher: ShoppingItem + ProductCandidate[] → MatchedProduct.

Given the item the user asked for and the candidates a portal returned, ask
the LLM to pick the best one and explain why. We get a confidence score so
the orchestrator can flag low-confidence picks for user review.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from src.llm.client import chat_json
from src.models import MatchedProduct, ProductCandidate, ShoppingItem

SYSTEM_PROMPT = """\
You are a careful product-matching assistant for Indian grocery shopping.
The user requested ONE item; you receive a list of candidate products from a
single portal's search results. Pick the BEST match and explain why.

Score the match on:
1. Product type matches (don't return cookies for "biscuits" if regular
   biscuits exist; don't return flavoured milk for plain "milk").
2. Pack size as close as possible to the requested quantity. Prefer hitting
   the requested quantity in one or two packs over many small ones.
3. Brand / variant preferences from `notes`, when present.
4. In stock.
5. Price (cheaper is better, but only as a tiebreaker — never sacrifice
   product correctness for price).

Output STRICT JSON:
{"chosen_index": <int>,        // 0-based index into the candidate list, or -1 if NONE is a reasonable match
 "confidence": <float 0-1>,
 "reason": "<one short sentence>"}

If chosen_index is -1, set confidence to 0.
"""

USER_TEMPLATE = """\
Requested item:
{item_json}

Candidates (0-indexed):
{candidates_json}
"""


def _candidate_summary(c: ProductCandidate, idx: int) -> dict[str, Any]:
    return {
        "index": idx,
        "title": c.title,
        "brand": c.brand,
        "pack_size": c.pack_size,
        "price_inr": c.price,
        "mrp_inr": c.mrp,
        "in_stock": c.in_stock,
    }


def match_product(
    item: ShoppingItem,
    candidates: list[ProductCandidate],
    *,
    llm: Callable[..., dict[str, Any]] = chat_json,
) -> MatchedProduct | None:
    """Pick the best candidate for ``item``.

    Returns ``None`` if the candidate list is empty or the LLM decides nothing
    is a good match (chosen_index == -1).
    """
    if not candidates:
        return None

    payload = {
        "item": item.model_dump(),
        "candidates": [_candidate_summary(c, i) for i, c in enumerate(candidates)],
    }
    user_msg = USER_TEMPLATE.format(
        item_json=json.dumps(item.model_dump(), indent=2, ensure_ascii=False),
        candidates_json=json.dumps(payload["candidates"], indent=2, ensure_ascii=False),
    )

    response = llm(
        system=SYSTEM_PROMPT,
        user=user_msg,
        payload_for_cache=payload,
    )

    chosen = response.get("chosen_index")
    if not isinstance(chosen, int):
        raise RuntimeError(f"LLM returned bad chosen_index: {response!r}")

    if chosen == -1 or not (0 <= chosen < len(candidates)):
        return None

    confidence = float(response.get("confidence", 0.0))
    reason = str(response.get("reason", "")).strip() or "(no reason given)"

    chosen_candidate = candidates[chosen]
    return MatchedProduct(
        **chosen_candidate.model_dump(),
        requested=item,
        confidence=max(0.0, min(1.0, confidence)),
        reason=reason,
        added_to_cart=False,
        add_error=None,
    )
