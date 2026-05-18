"""Zepto adapter.

Zepto is the friendliest of the three portals to automate:

* Stable browse URL — `https://www.zeptonow.com/search?query=...`
* JSON API for search results — intercept `**/api/v3/search**` to get
  authoritative product data (we do this and fall back to DOM scraping
  only if the response doesn't fire within a few seconds).
* Light bot detection — the stealth scripts in `browser/session.py` are
  enough; no proxy needed.
* **Prices come back in PAISE.** Centralised in :func:`_to_rupees`.

⚠️ **Selectors below were valid as of the research date.** If Zepto's
front-end changes, edit the SELECTORS dict at the top of this file —
nothing else.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote_plus

from playwright.async_api import Response, TimeoutError as PWTimeout

from src import config
from src.browser.session import interactive_login_pause
from src.browser.utils import (
    click_add_in_card_with_title,
    extract_product_cards,
    extract_product_cards_with_retries,
    jitter,
    parse_card_text,
    safe_click,
    screenshot,
    wait_for_any_selector,
)
from src.models import CartSummary, ProductCandidate, ShoppingItem
from src.portals.base import PortalAdapter, PortalUnavailable

ZEPTO_HOME = "https://www.zeptonow.com/"
ZEPTO_SEARCH = "https://www.zeptonow.com/search?query={q}"
ZEPTO_CART = "https://www.zeptonow.com/cart"

SELECTORS = {
    # Top-right account icon present only when logged in.
    "logged_in_indicator": [
        'a[href*="account"]',
        'button:has-text("Profile")',
        '[data-testid="user-account"]',
    ],
    "login_cta": [
        'button:has-text("Login")',
        'button:has-text("Sign in")',
    ],
    "location_pill": [
        '[data-testid="user-address"]',
        'button:has-text("Delivery in")',
        'header :text("Delivery in")',
    ],
    # Cart icon in the top-right header. Clicking it opens a slide-over.
    "cart_icon": [
        'a[href*="/cart"]',
        'button[aria-label="Cart"]',
        'a[aria-label="Cart"]',
        'header :text("Cart")',
    ],
    "cart_panel": [
        '[role="dialog"]',
        '[data-testid="cart-drawer"]',
        'aside:has-text("Cart")',
    ],
    "product_card": [
        '[data-testid="product-card"]',
        'a[href*="/pn/"]',
    ],
    "add_button_in_card": [
        'button:has-text("ADD")',
        'button:has-text("Add")',
    ],
    "qty_stepper_plus": [
        'button[aria-label="Increase quantity"]',
        'button:has-text("+")',
    ],
    "cart_subtotal": [
        ':text("Item Total") + *',
        ':text("Sub Total") + *',
    ],
    "cart_grand_total": [
        ':text("Grand Total") + *',
        ':text("To Pay") + *',
    ],
    "cart_delivery": [':text("Delivery") + *', ':text("Delivery Fee") + *'],
    "cart_handling": [':text("Handling") + *', ':text("Handling Charge") + *'],
    "cart_remove_item": [
        'button:has-text("Remove")',
        'button[aria-label="Remove item"]',
    ],
}


def _to_rupees(paise: Any) -> float:
    """Convert Zepto's paise (int) into INR float, defensively."""
    try:
        return round(int(paise) / 100, 2)
    except (TypeError, ValueError):
        return 0.0


def _extract_money(text: str | None) -> float:
    """Pull the first ₹ amount out of a string like '₹1,234.50' or 'Rs 99'."""
    if not text:
        return 0.0
    m = re.search(r"[\d,]+(?:\.\d+)?", text.replace(",", ""))
    return float(m.group(0)) if m else 0.0


def _candidate_from_api(p: dict) -> ProductCandidate | None:
    """Turn one product object from the /api/v3/search response into a candidate."""
    try:
        product = p.get("productResponse") or p
        variant = (
            product.get("primaryProductVariant")
            or product.get("productVariant")
            or product.get("primaryVariant")
            or {}
        )
        title = (
            product.get("name")
            or variant.get("name")
            or p.get("name")
            or ""
        ).strip()
        if not title:
            return None
        brand = (product.get("brand") or {}).get("name") if isinstance(product.get("brand"), dict) else product.get("brand")
        pack = (variant.get("formattedPacksize")
                or variant.get("packsize")
                or variant.get("pack_size")
                or "")
        price_paise = (
            variant.get("discountedSellingPrice")
            or variant.get("sellingPrice")
            or product.get("discountedSellingPrice")
            or product.get("sellingPrice")
            or 0
        )
        mrp_paise = variant.get("mrp") or product.get("mrp")
        in_stock = bool(variant.get("inventory", 1)) and not product.get("outOfStock", False)
        product_id = str(variant.get("id") or product.get("id") or "")
        slug = product.get("slug") or product.get("urlSlug") or ""
        return ProductCandidate(
            title=title,
            brand=brand if isinstance(brand, str) else None,
            pack_size=pack or "(unknown)",
            price=_to_rupees(price_paise),
            mrp=_to_rupees(mrp_paise) if mrp_paise else None,
            in_stock=in_stock,
            product_id=product_id or None,
            # `locator` is the product detail URL; clicking ADD happens there.
            locator=f"https://www.zeptonow.com/pn/{slug}/pvid/{product_id}" if slug and product_id else f'[data-testid="product-card"]:has-text("{title[:40]}")',
            image_url=None,
        )
    except Exception:
        return None


def _walk_for_products(node: Any, out: list[dict]) -> None:
    """Recursively pull anything that *looks* like a product object out of
    Zepto's nested response so we don't hard-code a fragile path."""
    if isinstance(node, dict):
        if "productResponse" in node or ("name" in node and ("primaryProductVariant" in node or "productVariant" in node)):
            out.append(node)
        for v in node.values():
            _walk_for_products(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_for_products(v, out)


class ZeptoAdapter(PortalAdapter):
    name = "zepto"
    home_url = ZEPTO_HOME
    cart_url = ZEPTO_CART

    async def ensure_logged_in(self) -> None:
        page = await self.page()
        await page.goto(self.home_url, wait_until="domcontentloaded")
        await jitter()
        sel = await wait_for_any_selector(page, SELECTORS["logged_in_indicator"], timeout_ms=4000)
        if sel:
            self.log.info("Already logged in.")
            return
        await interactive_login_pause(self.name)
        await page.reload(wait_until="domcontentloaded")

    async def ensure_location(self) -> None:
        page = await self.page()
        sel = await wait_for_any_selector(page, SELECTORS["location_pill"], timeout_ms=4000)
        if sel:
            self.log.info("Delivery location already set.")
            return
        await interactive_login_pause(
            self.name,
            prompt=f"\n  >>> Set delivery location to pincode {config.DELIVERY_PINCODE} on Zepto, then press Enter...",
        )

    async def search(self, item: ShoppingItem) -> list[ProductCandidate]:
        page = await self.page()
        url = ZEPTO_SEARCH.format(q=quote_plus(item.name))
        captured: list[Response] = []

        def _on_response(resp: Response) -> None:
            if "/api/v3/search" in resp.url and resp.request.method == "GET":
                captured.append(resp)

        page.on("response", _on_response)
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            # Wait briefly for the search XHR
            for _ in range(20):
                if captured:
                    break
                await asyncio.sleep(0.3)
        finally:
            page.remove_listener("response", _on_response)

        candidates: list[ProductCandidate] = []
        if captured:
            try:
                data = await captured[-1].json()
                products: list[dict] = []
                _walk_for_products(data, products)
                seen = set()
                for p in products:
                    cand = _candidate_from_api(p)
                    if cand and cand.title not in seen:
                        candidates.append(cand)
                        seen.add(cand.title)
                    if len(candidates) >= 12:
                        break
            except Exception as exc:
                self.log.warning("API parse failed: %s — falling back to DOM scrape", exc)

        if not candidates:
            # Generic DOM extractor — works regardless of CSS classes.
            try:
                # Wait until product cards have actually rendered (any ₹ in body)
                await page.wait_for_function(
                    "document.body && document.body.innerText.includes('\u20b9')",
                    timeout=10_000,
                )
            except Exception:
                pass
            cards = await extract_product_cards_with_retries(
                page, max_n=12, attempts=3, scroll_delta=600, wait_between_s=1.2
            )
            for c in cards:
                p = parse_card_text(c.get("text", ""), c.get("title", ""))
                href = c.get("href", "") or ""
                if href.startswith("/"):
                    href = f"https://www.zeptonow.com{href}"
                locator = href if href.startswith("http") else f"CARD::{p['title'][:60]}"
                candidates.append(ProductCandidate(
                    title=p["title"],
                    pack_size=p["pack_size"],
                    price=p["price"],
                    mrp=p["mrp"],
                    locator=locator,
                ))

        await jitter()
        return candidates

    async def _scrape_dom_cards(self, page) -> list[ProductCandidate]:
        # Kept for backward-compat / debugging; the generic extractor is preferred.
        cards = page.locator(SELECTORS["product_card"][0])
        n = min(await cards.count(), 12)
        out: list[ProductCandidate] = []
        for i in range(n):
            c = cards.nth(i)
            try:
                title = (await c.inner_text()).split("\n")[0][:120]
                href = await c.get_attribute("href") or ""
                price_text = await c.inner_text()
                price = _extract_money(re.search(r"₹[\d,]+(?:\.\d+)?", price_text).group(0)) if "₹" in price_text else 0.0
                out.append(ProductCandidate(
                    title=title, pack_size="(unknown)", price=price,
                    locator=f"https://www.zeptonow.com{href}" if href.startswith("/") else (href or f"a[href*=\"/pn/\"] >> nth={i}"),
                ))
            except Exception:
                continue
        return out

    async def add_to_cart(self, candidate: ProductCandidate) -> bool:
        page = await self.page()
        try:
            if candidate.locator.startswith("http"):
                await page.goto(candidate.locator, wait_until="domcontentloaded", timeout=20_000)
                await jitter()
                ok = await safe_click(page, SELECTORS["add_button_in_card"], timeout_ms=8000)
            elif candidate.locator.startswith("CARD::"):
                title_frag = candidate.locator.split("::", 1)[1][:40]
                # Find ANY clickable button labeled ADD that's inside an element containing the title text.
                ok = await click_add_in_card_with_title(page, title_frag)
            else:
                # Legacy path: locator is a CSS selector for the card.
                ok = await safe_click(
                    page,
                    [f'{candidate.locator} {sel}' for sel in SELECTORS["add_button_in_card"]],
                    timeout_ms=8000,
                )
            if not ok:
                self.log.warning("ADD button not found for %s", candidate.title)
            else:
                await jitter(0.6, 1.4)
            return ok
        except Exception as exc:
            self.log.warning("add_to_cart failed for %s: %s", candidate.title, exc)
            return False

    async def read_cart(self) -> CartSummary:
        page = await self.page()
        # Zepto's cart is a slide-over panel — there's no /cart URL (returns 404).
        # Make sure we're on a Zepto page first, then click the cart icon.
        if "zeptonow.com" not in (page.url or ""):
            try:
                await page.goto(self.home_url, wait_until="domcontentloaded", timeout=20_000)
                await jitter()
            except Exception:
                pass

        opened = await safe_click(page, SELECTORS["cart_icon"], timeout_ms=5000)
        if opened:
            await jitter(0.6, 1.2)

        body_text = ""
        try:
            # Prefer the panel text if we can find it; fall back to whole body.
            panel_sel = await wait_for_any_selector(page, SELECTORS["cart_panel"], timeout_ms=3000)
            if panel_sel:
                body_text = await page.locator(panel_sel).first.inner_text()
        except Exception:
            pass
        if not body_text:
            try:
                body_text = await page.locator("body").inner_text()
            except Exception:
                body_text = ""

        def _grab(label_patterns: list[str]) -> float:
            for pat in label_patterns:
                m = re.search(pat + r"[^₹]*₹\s*([\d,]+(?:\.\d+)?)", body_text, re.IGNORECASE)
                if m:
                    return float(m.group(1).replace(",", ""))
            return 0.0

        subtotal = _grab(["Item Total", "Sub Total", "Subtotal", "MRP"])
        delivery = _grab(["Delivery Fee", "Delivery Charge", "Delivery"])
        handling = _grab(["Handling Charge", "Handling", "Platform Fee"])
        grand = _grab(["Grand Total", "To Pay", "Total Payable", "Bill Total"])
        if grand == 0.0:
            grand = subtotal + delivery + handling

        shot = await screenshot(page, config.REPORTS_DIR / "_latest", f"zepto_cart")
        return CartSummary(
            portal=self.name,
            subtotal=subtotal,
            delivery_fee=delivery,
            handling_fee=handling,
            grand_total=grand,
            cart_url=page.url,
            screenshot_path=str(shot),
        )

    async def clear_cart(self) -> None:
        page = await self.page()
        if "zeptonow.com" not in (page.url or ""):
            try:
                await page.goto(self.home_url, wait_until="domcontentloaded", timeout=20_000)
            except Exception:
                return
        # Open the cart panel, then remove items one by one.
        await safe_click(page, SELECTORS["cart_icon"], timeout_ms=4000)
        await jitter(0.4, 0.8)
        for _ in range(20):
            removed = await safe_click(page, SELECTORS["cart_remove_item"], timeout_ms=1500)
            if not removed:
                break
            await jitter(0.2, 0.5)
