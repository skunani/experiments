"""LLM-driven ADD-button finder.

Used as a *fallback* when the deterministic Playwright/JS heuristics in
``src/browser/utils.py`` can't locate the right button. We collect the
clickable elements on the page (text, aria-label, data-testid, bounding
box, surrounding text), send a compact JSON description to the LLM, and
ask it to pick the one that adds the user's chosen product to cart. The
LLM returns an index; we click via mouse coordinates — bypassing all CSS
selectors entirely.

This keeps fast/cheap deterministic matching as the primary path while
giving the agent a "second brain" for edge cases (variant pickers,
unusual layouts, redesigns, A/B tests).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from playwright.async_api import Page

from src.llm.client import chat_json
from src.models import ProductCandidate

log = logging.getLogger("llm.find_button")


# --------------------------------------------------------------------- #
#  DOM collection                                                       #
# --------------------------------------------------------------------- #
_COLLECT_CLICKABLES_JS = r"""
(maxN) => {
  const items = Array.from(document.querySelectorAll(
    'button, [role="button"], a[href], div[data-testid], span[data-testid], ' +
    'div[aria-label], span[aria-label], div[onclick]'
  ));
  const out = [];
  for (const el of items) {
    const r = el.getBoundingClientRect();
    if (r.width < 12 || r.height < 12) continue;
    if (r.bottom < 0 || r.top > window.innerHeight + 200) continue;
    if (r.right < 0 || r.left > window.innerWidth + 200) continue;
    if (el.offsetParent === null && el.tagName !== 'A') continue;

    // Walk up to find the nearest "card" — first ancestor with an <img>
    // and at least 20 chars of text. We capture its text so the LLM has
    // product context to disambiguate.
    let card = null;
    let p = el.parentElement;
    for (let i = 0; i < 14 && p; i++) {
      if (p.querySelector('img, picture, source[srcset]')) {
        const t = (p.innerText || '').replace(/\s+/g, ' ').trim();
        if (t.length >= 20) { card = p; break; }
      }
      p = p.parentElement;
    }
    const cardText = card ? (card.innerText || '').slice(0, 400) : '';

    out.push({
      text: ((el.textContent || '').replace(/\s+/g, ' ').trim()).slice(0, 80),
      aria: (el.getAttribute('aria-label') || '').slice(0, 80),
      testid: (el.getAttribute('data-testid') || el.getAttribute('data-test') || '').slice(0, 60),
      tag: el.tagName.toLowerCase(),
      x: Math.round(r.left + r.width / 2),
      y: Math.round(r.top + r.height / 2),
      w: Math.round(r.width),
      h: Math.round(r.height),
      cardText,
    });
    if (out.length >= maxN) break;
  }
  return out;
}
"""


async def _collect_clickables(page: Page, max_n: int = 120) -> list[dict[str, Any]]:
    try:
        items = await page.evaluate(_COLLECT_CLICKABLES_JS, max_n)
    except Exception as exc:
        log.warning("clickable collection failed: %s", exc)
        return []
    return items or []


# --------------------------------------------------------------------- #
#  LLM prompt                                                           #
# --------------------------------------------------------------------- #
SYSTEM_PROMPT = """\
You are a precise UI automation assistant. The user wants to add ONE specific
product to their cart on an Indian grocery site (Swiggy Instamart / Zepto /
BigBasket).

You receive:
1. The product the user picked (title, price, pack).
2. A list of clickable elements currently visible on the page, each with:
   text, aria-label, data-testid, tag, bounding-box (x, y, w, h), and a short
   snippet of the surrounding "card" text (so you can see which product the
   button belongs to).

Pick the SINGLE element that, when clicked, will add THAT specific product
to the cart (or open its variant picker on portals that have one).

Rules:
- Prefer elements whose text is "ADD", "+", "ADD TO CART", or whose
  data-testid contains "add" / "buttonpair-add".
- Prefer elements whose surrounding cardText contains the product title.
- If the product is shown multiple times (sponsored + organic), pick the
  first one that matches.
- NEVER pick "View Cart", "Go to Cart", "Checkout", "Login", or buttons
  whose cardText matches a different product.
- If no element clearly adds this product, return idx=-1.

Output STRICT JSON:
{"idx": <int>,           // 0-based index into the elements list, or -1
 "confidence": <0..1>,
 "reason": "<one short sentence>"}
"""

USER_TEMPLATE = """\
PRODUCT TO ADD:
{product_json}

CLICKABLE ELEMENTS (0-indexed):
{elements_json}
"""


def _summarize_candidate(c: ProductCandidate) -> dict[str, Any]:
    return {
        "title": c.title,
        "brand": c.brand,
        "pack_size": c.pack_size,
        "price_inr": c.price,
    }


async def find_add_button(
    page: Page,
    candidate: ProductCandidate,
    *,
    max_elements: int = 120,
) -> dict[str, Any] | None:
    """Ask the LLM which clickable element on the current page is the ADD
    button for ``candidate``.

    Returns ``{x, y, idx, reason, confidence, element}`` on success, or
    ``None`` if the LLM declined to pick or nothing useful was found.
    """
    elements = await _collect_clickables(page, max_n=max_elements)
    if not elements:
        log.info("[ai] no clickable elements collected — nothing to ask LLM about")
        return None

    payload = {
        "product": _summarize_candidate(candidate),
        "elements": elements,
    }
    user_msg = USER_TEMPLATE.format(
        product_json=json.dumps(_summarize_candidate(candidate), indent=2, ensure_ascii=False),
        elements_json=json.dumps(elements, indent=1, ensure_ascii=False)[:18_000],
    )

    try:
        response = chat_json(
            system=SYSTEM_PROMPT,
            user=user_msg,
            payload_for_cache=payload,
        )
    except Exception as exc:
        log.warning("[ai] find_add_button LLM call failed: %s", exc)
        return None

    idx = response.get("idx")
    if not isinstance(idx, int) or idx < 0 or idx >= len(elements):
        log.info("[ai] LLM declined / invalid idx=%r for %r", idx, candidate.title)
        return None

    elem = elements[idx]
    return {
        "x": int(elem["x"]),
        "y": int(elem["y"]),
        "idx": idx,
        "reason": str(response.get("reason", ""))[:200],
        "confidence": float(response.get("confidence", 0.0)),
        "element": elem,
    }


async def click_add_button_with_ai(
    page: Page,
    candidate: ProductCandidate,
) -> bool:
    """Use the LLM to find and click the ADD button for ``candidate``.

    Returns ``True`` if a click was issued (the actual cart-update success
    must be verified by the caller).
    """
    info = await find_add_button(page, candidate)
    if not info:
        return False
    log.info(
        "[ai] clicking ADD via LLM for %r — idx=%d conf=%.2f reason=%s elem=%s",
        candidate.title,
        info["idx"],
        info["confidence"],
        info["reason"],
        {k: info["element"].get(k) for k in ("text", "aria", "testid", "tag")},
    )
    try:
        await page.mouse.click(info["x"], info["y"])
        return True
    except Exception as exc:
        log.warning("[ai] mouse.click(%d, %d) failed: %s", info["x"], info["y"], exc)
        return False
