"""BigBasket adapter.

BigBasket has the heaviest bot defenses of the three:

* Cloudflare with JS challenges, sometimes hCaptcha
* Datacenter IP blocking — a residential proxy may be required

This adapter:

1. Tries the normal stealth Chromium flow.
2. Detects challenge pages (Cloudflare interstitial, "Just a moment...",
   hCaptcha) and:
   - If `BIGBASKET_PROXY` is set, surfaces a clear instruction to retry through it
   - Otherwise raises :class:`PortalUnavailable` so the orchestrator can
     skip BigBasket gracefully and still produce a Zepto+Instamart report.
3. Uses the stable search URL `https://www.bigbasket.com/ps/?q=...`.
4. Reads the cart at `/basket/` (note: NOT `/cart/`).
"""

from __future__ import annotations

import asyncio
import re
from urllib.parse import quote_plus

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

BB_HOME = "https://www.bigbasket.com/"
BB_SEARCH = "https://www.bigbasket.com/ps/?q={q}"
BB_CART = "https://www.bigbasket.com/basket/"

SELECTORS = {
    "logged_in_indicator": [
        'a[href*="member-account"]',
        'a[qa="account"]',
        'span:has-text("Hi,")',
    ],
    "login_cta": ['button:has-text("Login")', 'a:has-text("Sign in")'],
    "location_pill": [
        '[qa="cur_loc_addr"]',
        'span:has-text("Delivery to")',
        'span:has-text("Pin")',
    ],
    "product_card": [
        '[qa="product_card"]',
        'div[class*="ProductCard"]',
        'section [class*="prod-deck-list"] > div',
    ],
    "card_title": [
        '[qa="product_name"]',
        'h3, a > span',
    ],
    "card_price": [
        '[qa="product_price"]',
        'span:has-text("₹")',
    ],
    "card_pack": ['[qa="product_pack"]', 'span:has-text("kg"), span:has-text("g"), span:has-text("L")'],
    "add_button": [
        'button:has-text("Add to basket")',
        'button:has-text("ADD TO BASKET")',
        'button:has-text("Add")',
    ],
    "cart_remove": [
        'button[aria-label="Remove"]',
        'a:has-text("Remove")',
    ],
}

CLOUDFLARE_INDICATORS = [
    "Just a moment",
    "cf-browser-verification",
    "challenge-platform",
    "Attention Required",
    "hcaptcha",
]


def _extract_money(text: str | None) -> float:
    if not text:
        return 0.0
    m = re.search(r"[\d,]+(?:\.\d+)?", text.replace(",", ""))
    return float(m.group(0)) if m else 0.0


class BigBasketAdapter(PortalAdapter):
    name = "bigbasket"
    home_url = BB_HOME
    cart_url = BB_CART

    async def _check_blocked(self) -> None:
        """Raise PortalUnavailable if the current page is a CF/captcha challenge."""
        page = await self.page()
        try:
            html = (await page.content())[:4000].lower()
        except Exception:
            return
        if any(ind.lower() in html for ind in CLOUDFLARE_INDICATORS):
            hint = (
                "BigBasket is showing a Cloudflare/captcha challenge."
            )
            if config.BIGBASKET_PROXY:
                hint += " (BIGBASKET_PROXY is set — retry might succeed; if not, the proxy IP may also be flagged.)"
            else:
                hint += " Consider configuring BIGBASKET_PROXY in .env to a residential proxy."
            raise PortalUnavailable(hint)

    async def ensure_logged_in(self) -> None:
        page = await self.page()
        try:
            await page.goto(self.home_url, wait_until="domcontentloaded", timeout=25_000)
        except Exception as exc:
            raise PortalUnavailable(f"Could not reach BigBasket: {exc}") from exc
        await jitter()
        await self._check_blocked()
        sel = await wait_for_any_selector(page, SELECTORS["logged_in_indicator"], timeout_ms=4000)
        if sel:
            self.log.info("Already logged in.")
            return
        await interactive_login_pause(self.name)
        await page.reload(wait_until="domcontentloaded")
        await self._check_blocked()

    async def ensure_location(self) -> None:
        page = await self.page()
        sel = await wait_for_any_selector(page, SELECTORS["location_pill"], timeout_ms=4000)
        if sel:
            self.log.info("Delivery location already set.")
            return
        await interactive_login_pause(
            self.name,
            prompt=f"\n  >>> Set delivery pincode {config.DELIVERY_PINCODE} on BigBasket, then press Enter...",
        )

    async def search(self, item: ShoppingItem) -> list[ProductCandidate]:
        page = await self.page()
        url = BB_SEARCH.format(q=quote_plus(item.name))
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25_000)
        except Exception as exc:
            self.log.warning("Search nav failed for %s: %s", item.name, exc)
            return []
        await self._check_blocked()

        # Wait for ANY ₹ to appear in the body — that's the strongest signal
        # that products have hydrated (cards initially render as skeletons).
        try:
            await page.wait_for_function(
                "document.body && document.body.innerText.includes('\u20b9')",
                timeout=15_000,
            )
        except Exception:
            try:
                await page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
        await jitter()

        # Generic, selector-agnostic extractor.
        cards = await extract_product_cards_with_retries(
            page, max_n=12, attempts=3, scroll_delta=600, wait_between_s=1.2
        )
        out: list[ProductCandidate] = []
        for c in cards:
            p = parse_card_text(c.get("text", ""), c.get("title", ""))
            href = c.get("href", "") or ""
            if href.startswith("/"):
                href = f"https://www.bigbasket.com{href}"
            out.append(ProductCandidate(
                title=p["title"],
                pack_size=p["pack_size"],
                price=p["price"],
                mrp=p["mrp"],
                locator=href if href.startswith("http") else f"CARD::{p['title'][:60]}",
            ))
        return out

    async def add_to_cart(self, candidate: ProductCandidate) -> bool:
        page = await self.page()
        try:
            if candidate.locator.startswith("CARD::"):
                title_frag = candidate.locator.split("::", 1)[1][:40]
                ok = await click_add_in_card_with_title(page, title_frag)
            elif candidate.locator.startswith("http"):
                await page.goto(candidate.locator, wait_until="domcontentloaded", timeout=20_000)
                await jitter()
                ok = await safe_click(page, SELECTORS["add_button"], timeout_ms=8000)
            else:
                # Legacy path: locator is a CSS selector for the card.
                card = page.locator(candidate.locator)
                await card.scroll_into_view_if_needed(timeout=5000)
                ok = False
                for sel in SELECTORS["add_button"]:
                    try:
                        btn = card.locator(sel).first
                        if await btn.is_visible(timeout=1500):
                            await btn.click(timeout=5000)
                            ok = True
                            break
                    except Exception:
                        continue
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
        await page.goto(self.cart_url, wait_until="domcontentloaded", timeout=20_000)
        await self._check_blocked()
        await jitter()
        body_text = await page.locator("body").inner_text()

        def _grab(labels: list[str]) -> float:
            for label in labels:
                m = re.search(label + r"[^₹]*₹\s*([\d,]+(?:\.\d+)?)", body_text, re.IGNORECASE)
                if m:
                    return float(m.group(1).replace(",", ""))
            return 0.0

        subtotal = _grab(["Sub\\s*Total", "Item Total", "Basket Total"])
        delivery = _grab(["Delivery Charges", "Delivery Charge", "Delivery"])
        handling = _grab(["Handling", "Service Fee", "Platform"])
        discount = _grab(["Super Savings", "Discount", "Total Savings"])
        grand = _grab(["Order Total", "Grand Total", "To Pay", "Total Payable"])
        if grand == 0.0:
            grand = subtotal + delivery + handling - discount

        shot = await screenshot(page, config.REPORTS_DIR / "_latest", "bigbasket_cart")
        return CartSummary(
            portal=self.name,
            subtotal=subtotal,
            delivery_fee=delivery,
            handling_fee=handling,
            discount=discount,
            grand_total=grand,
            cart_url=self.cart_url,
            screenshot_path=str(shot),
        )

    async def clear_cart(self) -> None:
        page = await self.page()
        await page.goto(self.cart_url, wait_until="domcontentloaded", timeout=20_000)
        for _ in range(50):
            removed = await safe_click(page, SELECTORS["cart_remove"], timeout_ms=1500)
            if not removed:
                break
            await jitter(0.2, 0.5)
