"""Swiggy Instamart adapter.

Instamart's web app is a heavily-React'd SPA with hashed CSS classes — DOM
scraping is brittle. Instead, this adapter uses the **internal JSON API**
that the SPA itself calls:

  POST /api/instamart/home/select-location/v2   -> resolves lat/lng to a `storeId`
  POST /api/instamart/search/v2?storeId=...     -> list of products

Add-to-cart is still done through the UI (clicking the "+" button on a
product card or detail page) because the cart-API flow needs CSRF tokens
and order-session cookies that are easy to miss.

The `storeId` is location-specific and short-lived; we resolve it on every
run rather than caching it, which is fast enough.

⚠️ Selectors below were valid as of the research date — edit SELECTORS at
the top of this file when Instamart re-skins.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.parse import quote_plus

from src import config
from src.browser.session import interactive_login_pause
from src.browser.utils import (
    click_add_in_card_with_title,
    dump_page_for_debug,
    extract_product_cards,
    extract_product_cards_with_retries,
    jitter,
    parse_card_text,
    safe_click,
    screenshot,
    select_variant_in_modal,
    wait_for_any_selector,
)
from src.models import CartSummary, ProductCandidate, ShoppingItem
from src.portals.base import PortalAdapter, PortalUnavailable

INSTAMART_HOME = "https://www.swiggy.com/instamart"
INSTAMART_CART = "https://www.swiggy.com/instamart/cart"
INSTAMART_SEARCH_PAGE = "https://www.swiggy.com/instamart/search?custom_back=true&query={q}"
SELECT_LOCATION_API = "https://www.swiggy.com/api/instamart/home/select-location/v2"
SEARCH_API = "https://www.swiggy.com/api/instamart/search/v2"

SELECTORS = {
    "logged_in_indicator": [
        'a[href*="/account"]',
        'span:has-text("Account")',
        '[data-testid="account-icon"]',
    ],
    "login_cta": ['button:has-text("Sign In")', 'a:has-text("Sign in")'],
    "location_pill": [
        'header :text("Delivery in")',
        '[data-testid="address-name"]',
    ],
    "search_card_add": [
        'button[data-testid="add-cart-button"]',
        'div[data-testid="add-button"]',
        'button:has-text("ADD")',
    ],
    "qty_increment": [
        'button[data-testid="increment-button"]',
        'button[aria-label="Increase"]',
    ],
    "cart_remove": [
        'button[data-testid="decrement-button"]',
        'button:has-text("Remove")',
    ],
}


def _walk_for_products(node: Any, out: list[dict]) -> None:
    if isinstance(node, dict):
        # Heuristic: a "product" has a name + price-related field
        if (
            isinstance(node.get("display_name") or node.get("name"), str)
            and any(k in node for k in ("price", "variations", "pricing", "default_variant"))
        ):
            out.append(node)
        for v in node.values():
            _walk_for_products(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_for_products(v, out)


def _candidate_from_api(p: dict) -> ProductCandidate | None:
    try:
        title = (p.get("display_name") or p.get("name") or "").strip()
        if not title:
            return None
        # Instamart gives a list of variations; first one is usually the one shown
        variations = p.get("variations") or []
        var = variations[0] if variations else p
        price = float(
            (var.get("price") or {}).get("offer_price")
            or (var.get("price") or {}).get("store_price")
            or var.get("offer_price")
            or var.get("store_price")
            or var.get("mrp")
            or 0
        )
        mrp = float(
            (var.get("price") or {}).get("mrp")
            or var.get("mrp")
            or 0
        ) or None
        pack = var.get("quantity") or var.get("unit_of_measure") or "(unknown)"
        product_id = str(p.get("product_id") or var.get("product_id") or p.get("id") or "")
        in_stock = not bool(var.get("inventory", {}).get("out_of_stock", False))
        return ProductCandidate(
            title=title,
            brand=p.get("brand"),
            pack_size=str(pack),
            price=price,
            mrp=mrp,
            in_stock=in_stock,
            product_id=product_id or None,
            # Locator: the search-results page filtered by the product name.
            # add_to_cart will navigate there and click ADD on the matching card.
            locator=f"INSTAMART_SEARCH::{title}",
        )
    except Exception:
        return None


class InstamartAdapter(PortalAdapter):
    name = "instamart"
    home_url = INSTAMART_HOME
    cart_url = INSTAMART_CART

    def __init__(self, session, **kw):
        super().__init__(session, **kw)
        self._store_id: str | None = None

    async def ensure_logged_in(self) -> None:
        page = await self.page()
        url = self.home_url
        if config.DELIVERY_LAT is not None and config.DELIVERY_LNG is not None:
            url = f"{self.home_url}?lat={config.DELIVERY_LAT}&lng={config.DELIVERY_LNG}"
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25_000)
        except Exception as exc:
            raise PortalUnavailable(f"Could not reach Instamart: {exc}") from exc
        await jitter()
        sel = await wait_for_any_selector(page, SELECTORS["logged_in_indicator"], timeout_ms=4000)
        if sel:
            self.log.info("Already logged in.")
            return
        await interactive_login_pause(self.name)
        await page.reload(wait_until="domcontentloaded")

    async def ensure_location(self) -> None:
        page = await self.page()
        # Resolve storeId via the JSON API; this also confirms the location is honored.
        # If this fails we don't bail — search() will fall back to the public UI.
        if config.DELIVERY_LAT is None or config.DELIVERY_LNG is None:
            self.log.warning(
                "Instamart: DELIVERY_LAT/LNG not set in .env — "
                "API search disabled; will fall back to UI scrape."
            )
            return
        # Make sure we're actually on the Swiggy domain so cookies are set
        # before calling the internal API.
        if "swiggy.com" not in (page.url or ""):
            try:
                await page.goto(self.home_url, wait_until="domcontentloaded", timeout=25_000)
                await jitter()
            except Exception as exc:
                self.log.warning("Could not reach Instamart home: %s", exc)
                return

        try:
            resp = await page.request.post(
                SELECT_LOCATION_API,
                data=json.dumps({
                    "data": {
                        "lat": config.DELIVERY_LAT,
                        "lng": config.DELIVERY_LNG,
                        "clientId": "INSTAMART-APP",
                    }
                }),
                headers={"Content-Type": "application/json"},
            )
            if resp.status >= 400:
                self.log.warning(
                    "Instamart select-location HTTP %s — falling back to UI search",
                    resp.status,
                )
                return
            data = await resp.json()
        except Exception as exc:
            self.log.warning("Instamart select-location failed (%s) — UI fallback only", exc)
            return

        store_id = self._extract_store_id(data)
        if not store_id:
            try:
                debug_dir = config.REPORTS_DIR / "_latest" / "debug"
                debug_dir.mkdir(parents=True, exist_ok=True)
                (debug_dir / "instamart_select_location.json").write_text(
                    json.dumps(data, indent=2)[:200_000], encoding="utf-8"
                )
            except Exception:
                pass
            self.log.warning(
                "Could not extract storeId from select-location response — "
                "falling back to UI scrape (response saved to reports/_latest/debug/)."
            )
            return
        self._store_id = store_id
        self.log.info("Resolved Instamart storeId=%s", store_id)

    @staticmethod
    def _extract_store_id(node: Any) -> str | None:
        # BFS for the first key that looks like a store/pod id.
        from collections import deque
        q = deque([node])
        while q:
            cur = q.popleft()
            if isinstance(cur, dict):
                for k in ("storeId", "podId", "store_id", "pod_id"):
                    if k in cur and cur[k]:
                        return str(cur[k])
                q.extend(cur.values())
            elif isinstance(cur, list):
                q.extend(cur)
        return None

    async def search(self, item: ShoppingItem) -> list[ProductCandidate]:
        if not self._store_id:
            try:
                await self.ensure_location()
            except PortalUnavailable as exc:
                self.log.warning("Instamart location not resolved: %s", exc)

        page = await self.page()
        candidates: list[ProductCandidate] = []

        # 1. Try the JSON API if we have a storeId.
        if self._store_id:
            try:
                resp = await page.request.post(
                    f"{SEARCH_API}?offset=0&storeId={self._store_id}&primaryStoreId={self._store_id}",
                    data=json.dumps({
                        "query": item.name,
                        "page_type": "INSTAMART_AUTO_SUGGEST_PAGE",
                        "facets": [],
                    }),
                    headers={"Content-Type": "application/json"},
                )
                if resp.status < 400:
                    data = await resp.json()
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
                    if not candidates:
                        # Save the raw response so we can see why it parsed to 0.
                        try:
                            debug_dir = config.REPORTS_DIR / "_latest" / "debug"
                            debug_dir.mkdir(parents=True, exist_ok=True)
                            (debug_dir / f"instamart_search_{item.name[:20]}.json").write_text(
                                json.dumps(data, indent=2)[:200_000], encoding="utf-8"
                            )
                            self.log.warning(
                                "Instamart API returned 0 parseable products for %r; "
                                "raw response saved to reports/_latest/debug/",
                                item.name,
                            )
                        except Exception:
                            pass
                else:
                    self.log.warning("Instamart search HTTP %s for %s", resp.status, item.name)
            except Exception as exc:
                self.log.warning("Instamart API search failed for %s: %s", item.name, exc)

        # 2. Fallback to UI scrape — the search page is publicly browsable.
        if not candidates:
            search_url = INSTAMART_SEARCH_PAGE.format(q=quote_plus(item.name))
            try:
                await page.goto(
                    search_url,
                    wait_until="domcontentloaded",
                    timeout=25_000,
                )
                # Wait for product cards to render. We can't wait for `₹` in
                # body text — Instamart renders the rupee glyph via a CSS
                # pseudo-element, so it never appears in innerText. Instead
                # wait for several product-card "ADD" controls to mount.
                try:
                    await page.wait_for_function(
                        r"""
                        () => {
                          const adds = document.querySelectorAll(
                            '[data-testid*="add" i], [data-testid*="ADD"], button[aria-label*="add" i]'
                          );
                          return adds.length >= 3;
                        }
                        """,
                        timeout=18_000,
                    )
                except Exception:
                    # Fallback wait — at least let the page settle a bit.
                    try:
                        await page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                # Give React Suspense a beat to finish rendering product tiles.
                await jitter(0.6, 1.2)
                cards = await extract_product_cards_with_retries(
                    page, max_n=12, attempts=3, scroll_delta=600, wait_between_s=1.5
                )
                self.log.info(
                    "Instamart UI fallback found %d cards for %r at %s",
                    len(cards), item.name, page.url,
                )
                for c in cards:
                    p = parse_card_text(c.get("text", ""), c.get("title", ""))
                    candidates.append(ProductCandidate(
                        title=p["title"],
                        pack_size=p["pack_size"],
                        price=p["price"],
                        mrp=p["mrp"],
                        locator=f"CARD::{p['title'][:60]}",
                    ))
                # Final-line diagnostics: when UI also yields nothing, dump
                # the page so we can see what the automated browser is
                # actually rendering (location gate? bot wall? empty results?).
                if not candidates:
                    try:
                        debug_dir = config.REPORTS_DIR / "_latest" / "debug"
                        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", item.name)[:40]
                        target = await dump_page_for_debug(
                            page, debug_dir, f"instamart_failed_search_{safe_name}"
                        )
                        self.log.warning(
                            "Instamart UI fallback also returned 0 for %r — "
                            "page dump saved to %s (open screenshot.png + page.html "
                            "+ snapshot.json to diagnose).",
                            item.name, target,
                        )
                    except Exception as exc:
                        self.log.warning("Instamart debug dump failed: %s", exc)
            except Exception as exc:
                self.log.warning("Instamart UI fallback failed for %s: %s", item.name, exc)

        await jitter(0.3, 0.8)
        return candidates

    async def add_to_cart(self, candidate: ProductCandidate) -> bool:
        page = await self.page()
        title = candidate.title
        try:
            if candidate.locator.startswith("CARD::"):
                title_frag = candidate.locator.split("::", 1)[1][:40]
                # Try clicking ADD on the current page first.
                ok = await click_add_in_card_with_title(page, title_frag)
                if ok:
                    await jitter(0.5, 1.0)
                    await self._handle_variant_modal(candidate)
                    return True
                # Otherwise navigate to a search page filtered to this title and retry.
                await page.goto(
                    INSTAMART_SEARCH_PAGE.format(q=quote_plus(title_frag)),
                    wait_until="domcontentloaded",
                    timeout=20_000,
                )
                try:
                    await page.wait_for_function(
                        r"""() => document.querySelectorAll(
                          '[data-testid*=\"add\" i], button[aria-label*=\"add\" i]'
                        ).length >= 3""",
                        timeout=10_000,
                    )
                except Exception:
                    pass
                ok = await click_add_in_card_with_title(page, title_frag)
                if not ok:
                    ok = await safe_click(page, SELECTORS["search_card_add"], timeout_ms=4000)
                if ok:
                    await jitter(0.5, 1.0)
                    await self._handle_variant_modal(candidate)
            elif candidate.locator.startswith("INSTAMART_SEARCH::"):
                title = candidate.locator.split("::", 1)[1]
                await page.goto(
                    INSTAMART_SEARCH_PAGE.format(q=quote_plus(title[:60])),
                    wait_until="domcontentloaded",
                    timeout=20_000,
                )
                await jitter()
                ok = await click_add_in_card_with_title(page, title[:40])
                if not ok:
                    ok = await safe_click(page, SELECTORS["search_card_add"], timeout_ms=8000)
                if ok:
                    await jitter(0.5, 1.0)
                    await self._handle_variant_modal(candidate)
            else:
                await page.goto(candidate.locator, wait_until="domcontentloaded", timeout=20_000)
                await jitter()
                ok = await safe_click(page, SELECTORS["search_card_add"], timeout_ms=8000)
                if ok:
                    await self._handle_variant_modal(candidate)

            if not ok:
                self.log.warning("ADD button not found for %s", title)
            else:
                await jitter(0.6, 1.4)
            return ok
        except Exception as exc:
            self.log.warning("add_to_cart failed for %s: %s", title, exc)
            return False

    async def _handle_variant_modal(self, candidate: ProductCandidate) -> None:
        """If Instamart shows a 'choose pack size' bottom-sheet after the
        first ADD click, pick the variant matching the candidate's price
        (most reliable — bundle modals show '1 ltr ×N' rows where only
        price disambiguates) or pack size, and click any final Confirm."""
        page = await self.page()
        result = await select_variant_in_modal(
            page,
            preferred_pack=candidate.pack_size,
            preferred_price=candidate.price if candidate.price > 0 else None,
            wait_ms=2500,
            confirm_after=True,
        )
        if result.get("clicked"):
            self.log.info(
                "[instamart] variant modal handled for %r — matched=%s price=%s confirmed=%s",
                candidate.title,
                result.get("matched"),
                result.get("price", ""),
                result.get("confirmed", False),
            )
            await jitter(0.5, 1.0)
        elif result.get("reason") and result.get("reason") != "no-modal":
            self.log.warning(
                "[instamart] variant modal opened but click failed for %r: %s",
                candidate.title, result.get("reason"),
            )

    async def read_cart(self) -> CartSummary:
        page = await self.page()
        await page.goto(self.cart_url, wait_until="domcontentloaded", timeout=20_000)
        await jitter()
        body_text = await page.locator("body").inner_text()

        def _grab(labels: list[str]) -> float:
            for label in labels:
                m = re.search(label + r"[^₹]*₹\s*([\d,]+(?:\.\d+)?)", body_text, re.IGNORECASE)
                if m:
                    return float(m.group(1).replace(",", ""))
            return 0.0

        subtotal = _grab(["Item Total", "Sub Total", "Subtotal", "MRP"])
        delivery = _grab(["Delivery Fee", "Delivery Charge", "Delivery Partner Fee"])
        handling = _grab(["Handling Charge", "Handling Fee", "Platform Fee"])
        grand = _grab(["Grand Total", "To Pay", "Total Payable", "Bill Total"])
        if grand == 0.0:
            grand = subtotal + delivery + handling

        shot = await screenshot(page, config.REPORTS_DIR / "_latest", "instamart_cart")
        return CartSummary(
            portal=self.name,
            subtotal=subtotal,
            delivery_fee=delivery,
            handling_fee=handling,
            grand_total=grand,
            cart_url=self.cart_url,
            screenshot_path=str(shot),
        )

    async def clear_cart(self) -> None:
        page = await self.page()
        await page.goto(self.cart_url, wait_until="domcontentloaded", timeout=20_000)
        # Click the decrement button on each line until the cart is empty.
        for _ in range(50):
            removed = await safe_click(page, SELECTORS["cart_remove"], timeout_ms=1500)
            if not removed:
                break
            await jitter(0.2, 0.5)
