"""Small async helpers for Playwright pages."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path

from playwright.async_api import BrowserContext, Page, TimeoutError as PWTimeout

log = logging.getLogger("browser.utils")

# Resource types that we abort during search / add-to-cart to speed up runs.
HEAVY_RESOURCE_TYPES = {"image", "font", "media", "stylesheet"}


async def install_route_block(context: BrowserContext) -> None:
    """Block heavy assets to make browsing 2-3x faster."""
    async def _route(route):
        if route.request.resource_type in HEAVY_RESOURCE_TYPES:
            await route.abort()
        else:
            await route.continue_()
    await context.route("**/*", _route)


async def remove_route_block(context: BrowserContext) -> None:
    """Re-enable all assets — call before taking a cart screenshot."""
    await context.unroute("**/*")


async def wait_for_any_selector(
    page: Page, selectors: list[str], timeout_ms: int = 10_000
) -> str | None:
    """Wait for any of ``selectors`` to appear; return the matching one."""
    deadline = asyncio.get_event_loop().time() + timeout_ms / 1000
    while asyncio.get_event_loop().time() < deadline:
        for sel in selectors:
            try:
                if await page.locator(sel).first.is_visible(timeout=500):
                    return sel
            except PWTimeout:
                pass
            except Exception:
                pass
        await asyncio.sleep(0.1)
    return None


async def safe_click(
    page: Page, selectors: list[str], timeout_ms: int = 10_000
) -> bool:
    """Click the first selector that becomes visible. Return True on success."""
    sel = await wait_for_any_selector(page, selectors, timeout_ms=timeout_ms)
    if not sel:
        return False
    try:
        await page.locator(sel).first.click(timeout=timeout_ms)
        return True
    except Exception:
        return False


async def screenshot(page: Page, dest_dir: Path, name: str) -> Path:
    """Save a full-page screenshot. Returns the file path."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%H%M%S")
    out = dest_dir / f"{name}_{stamp}.png"
    await page.screenshot(path=str(out), full_page=True)
    return out


async def jitter(min_s: float = 0.4, max_s: float = 1.2) -> None:
    """Sleep a small random interval to mimic human-ish pacing."""
    import random
    await asyncio.sleep(random.uniform(min_s, max_s))


# JavaScript that walks the DOM and returns "product card-like" elements.
# A card is the smallest enclosing element that contains:
#   - an "ADD" / "Add" / "+" button (or [role=button], or div/span with
#     data-testid containing "add", or aria-label containing "add to cart")
#   - an <img>, <picture>, or a CSS background-image
#
# NOTE: we deliberately do NOT require a literal `₹` in the card text.
# Instamart renders the rupee symbol via a CSS ::before pseudo-element so
# `innerText` returns price digits without any currency marker. Requiring
# `₹` would silently drop every Instamart card. We anchor on ADD-button +
# image instead, and let `parse_card_text` find the price by structure.
#
# This is selector-agnostic and survives most front-end re-skins.
_PRODUCT_CARD_JS = r"""
(maxN) => {
  const RUPEE = '\u20b9';

  const isAddBtn = (el) => {
    if (!el) return false;
    const text = (el.textContent || '').trim();
    const upper = text.toUpperCase();
    if (upper === 'ADD' || upper === '+' || upper === 'ADD +' ||
        upper.startsWith('ADD ') || upper.startsWith('ADD+')) return true;
    if (upper === 'ADD TO CART' || upper === 'ADD TO BASKET') return true;
    const aria = (el.getAttribute && el.getAttribute('aria-label') || '').toLowerCase();
    if (aria.includes('add to cart') || aria.includes('add to basket') ||
        aria.includes('add item') || aria === 'add') return true;
    const dtid = (el.getAttribute && (el.getAttribute('data-testid') || el.getAttribute('data-test'))) || '';
    if (/(?:^|[-_])add(?:[-_]|$)/i.test(dtid) ||
        /add[-_]?(cart|basket|button|to)/i.test(dtid) ||
        /buttonpair[-_]?add/i.test(dtid)) return true;
    return false;
  };

  const hasImage = (el) => {
    if (el.querySelector('img, picture, source[srcset]')) return true;
    const candidates = [el, ...el.querySelectorAll('div, span, a')].slice(0, 60);
    for (const c of candidates) {
      try {
        const bg = window.getComputedStyle(c).backgroundImage || '';
        if (bg && bg !== 'none' && bg.includes('url(')) return true;
      } catch (e) {}
    }
    return false;
  };

  const buttons = Array.from(document.querySelectorAll(
    'button, [role="button"], a, div[data-testid], span[data-testid], div[aria-label], span[aria-label]'
  )).filter(isAddBtn);

  const out = [];
  const seen = new Set();
  for (const btn of buttons) {
    let el = btn.parentElement;
    for (let i = 0; i < 14 && el; i++) {
      const t = el.innerText || '';
      // Card: smallest ancestor that contains an image AND substantive text.
      // The "substantive text" guard is essential — Instamart's "+" button
      // is positioned absolute over the image, so the smallest img-ancestor
      // is just the image div with empty innerText. We need to walk up
      // until we hit the actual card container that holds title + price.
      const hasImg = !!el.querySelector('img, picture, source[srcset]');
      const textLen = t.replace(/\s+/g, ' ').trim().length;
      if (hasImg && textLen >= 20) {
        if (!seen.has(el) && el.offsetWidth > 60 && el.offsetHeight > 60) {
          seen.add(el);
          const lines = t.split('\n').map(s => s.trim()).filter(Boolean);
          const titleLine = lines.find(s =>
            s.length > 4 &&
            !s.includes(RUPEE) &&
            !/^(ADD|\+|MRP|OFF|ADD TO CART|ADD TO BASKET)$/i.test(s) &&
            !/^\d+\s*%\s*OFF$/i.test(s) &&
            !/^\d+\s*MINS?$/i.test(s) &&
            !/^\d+(\.\d+)?\s*(ml|g|kg|l|ltr|litre|liter|pcs|piece|pack|combo)\s*$/i.test(s)
          ) || '';
          const link = el.querySelector('a[href]');
          out.push({
            text: t.slice(0, 1500),
            title: titleLine.slice(0, 160),
            href: link ? link.getAttribute('href') : '',
          });
        }
        break;
      }
      el = el.parentElement;
    }
    if (out.length >= maxN) break;
  }
  return out;
}
"""


async def extract_product_cards(page: Page, max_n: int = 12) -> list[dict]:
    """Generic product card finder — works regardless of CSS class names.

    Returns a list of dicts with keys: text, title, href.
    """
    try:
        return await page.evaluate(_PRODUCT_CARD_JS, max_n)
    except Exception:
        return []


async def extract_product_cards_with_retries(
    page: Page,
    *,
    max_n: int = 12,
    attempts: int = 3,
    scroll_delta: int = 600,
    wait_between_s: float = 1.5,
) -> list[dict]:
    """Run extract_product_cards up to ``attempts`` times, scrolling between
    attempts to trigger lazy-load / IntersectionObserver-driven hydration.
    """
    last: list[dict] = []
    for i in range(max(1, attempts)):
        cards = await extract_product_cards(page, max_n=max_n)
        if cards:
            return cards
        last = cards
        if i < attempts - 1:
            try:
                await page.evaluate("(d) => window.scrollBy(0, d)", scroll_delta)
            except Exception:
                pass
            await asyncio.sleep(wait_between_s)
    return last


async def dump_page_for_debug(page: Page, dest_dir: Path, name: str) -> Path:
    """Save a screenshot, HTML, URL, and a quick DOM snapshot to ``dest_dir/name``.

    Used when extraction returns zero candidates so we can diagnose what the
    automated browser is actually rendering.
    """
    dest_dir = Path(dest_dir)
    target = dest_dir / name
    target.mkdir(parents=True, exist_ok=True)
    try:
        await page.screenshot(path=str(target / "screenshot.png"), full_page=True)
    except Exception as exc:
        log.warning("dump_page_for_debug screenshot failed: %s", exc)
    try:
        html = await page.content()
        (target / "page.html").write_text(html[:1_500_000], encoding="utf-8")
    except Exception as exc:
        log.warning("dump_page_for_debug html failed: %s", exc)
    try:
        snapshot = await page.evaluate(r"""
        () => {
          const RUPEE = '\u20b9';
          const body = document.body ? (document.body.innerText || '') : '';
          return {
            url: location.href,
            title: document.title,
            bodyTextLen: body.length,
            bodyTextSnippet: body.slice(0, 4000),
            rupeeCount: (body.match(/\u20b9/g) || []).length,
            buttonCount: document.querySelectorAll('button').length,
            roleButtonCount: document.querySelectorAll('[role="button"]').length,
            imgCount: document.querySelectorAll('img').length,
            pictureCount: document.querySelectorAll('picture').length,
            iframeCount: document.querySelectorAll('iframe').length,
            anchorCount: document.querySelectorAll('a').length,
            dataTestIds: Array.from(new Set(
              Array.from(document.querySelectorAll('[data-testid]'))
                   .map(e => e.getAttribute('data-testid'))
                   .filter(Boolean)
            )).slice(0, 40),
          };
        }
        """)
        (target / "snapshot.json").write_text(
            json.dumps(snapshot, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        log.warning("dump_page_for_debug snapshot failed: %s", exc)
    try:
        cookies = await page.context.cookies()
        (target / "cookies.json").write_text(
            json.dumps(cookies, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as exc:
        log.warning("dump_page_for_debug cookies failed: %s", exc)
    return target


def parse_card_text(text: str, title_hint: str = "") -> dict:
    """Pull title / price / mrp / pack from the visible text of a product card."""
    import re

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Lines that are obviously NOT the product name.
    badge_patterns = [
        r"^\d+\s*%\s*OFF$",                 # "52% OFF"
        r"^OFF$", r"^MRP$", r"^ADD$", r"^\+$",
        r"^ADD\s*TO\s*(CART|BASKET)$",      # "ADD TO CART"
        r"^\d+(\.\d+)?\s*[★\u2605]",        # "4.5 ★"
        r"^\(\d+(\.\d+)?[KkMm]?\+?\)$",     # "(1.2K+)"
        r"^\d+\s*mins?$", r"^\d+\s*MINS?$", # "8 mins"
        r"^Best\s*(Seller|Price)$",
        r"^Save\s*₹",
        r"^Lowest\s*Price$",
        r"^\d+%$",
    ]
    badge_re = re.compile("|".join(badge_patterns), re.IGNORECASE)

    def _looks_like_title(ln: str) -> bool:
        if "₹" in ln:
            return False
        if len(ln) < 8:
            return False
        if badge_re.search(ln):
            return False
        # Skip lines that are entirely numbers/units (pack lines)
        if re.fullmatch(r"[\d.,\s]*(kg|g|ml|L|ltr|litre|liter|pack|pcs|piece|combo|x\s*\d)+\s*", ln, re.IGNORECASE):
            return False
        return True

    # Title: prefer the hint, else the LONGEST title-like line (real names are
    # typically much longer than badges/pack labels).
    title = title_hint if (title_hint and _looks_like_title(title_hint)) else ""
    if not title:
        candidates = [ln for ln in lines if _looks_like_title(ln)]
        if candidates:
            title = max(candidates, key=len)
        else:
            # Last resort: first non-₹ line
            title = next((ln for ln in lines if "₹" not in ln and len(ln) > 3), "(unknown)")

    pack = next(
        (ln for ln in lines if re.search(r"\b(kg|g|ml|L|ltr|litre|liter|pack|pcs|piece|combo|x\s*\d)\b", ln, re.IGNORECASE) and "₹" not in ln),
        "(unknown)",
    )

    prices = re.findall(r"₹\s*([\d,]+(?:\.\d+)?)", text)
    if prices:
        price = float(prices[0].replace(",", ""))
        mrp = None
        if len(prices) > 1:
            candidate = float(prices[1].replace(",", ""))
            if candidate > price:
                mrp = candidate
    else:
        # Fallback for portals (e.g., Instamart) that render the rupee glyph
        # via a CSS ::before pseudo-element. innerText contains only the
        # digits. Pull standalone integer/decimal lines that aren't pack
        # sizes, badges, ratings, or delivery times.
        bare_lines: list[float] = []
        for ln in lines:
            if "₹" in ln or len(ln) > 12:
                continue
            if badge_re.search(ln):
                continue
            # Pack sizes like "450 ml", "1 ltr"
            if re.search(r"\d+(\.\d+)?\s*(ml|g|kg|l|ltr|litre|liter|pcs|piece|pack|combo)\b", ln, re.IGNORECASE):
                continue
            # Delivery time like "13 MINS", "8 mins"
            if re.fullmatch(r"\d+\s*MINS?", ln, re.IGNORECASE):
                continue
            # Ad/promotional badges already handled by badge_re; also drop "Ad"
            if ln.strip().lower() in ("ad", "previously bought", "free delivery"):
                continue
            m = re.fullmatch(r"\s*(\d{1,5}(?:\.\d{1,2})?)\s*", ln)
            if m:
                try:
                    bare_lines.append(float(m.group(1)))
                except ValueError:
                    pass
        # Heuristic: the first such number is the price; the second (if
        # larger) is the MRP. Restrict to plausible grocery prices.
        bare_lines = [n for n in bare_lines if 1 <= n <= 99_999]
        price = bare_lines[0] if bare_lines else 0.0
        mrp = None
        if len(bare_lines) >= 2 and bare_lines[1] > price:
            mrp = bare_lines[1]

    return {"title": title or "(unknown)", "pack_size": pack, "price": price, "mrp": mrp}


# JS: find a product card whose text contains the given title fragment, then
# click the ADD / + button inside it. Returns true on success.
#
# We deliberately do NOT require `₹` in the card text — Instamart renders
# the rupee glyph via a CSS pseudo-element so `innerText` would never
# contain it. Matching just on the title fragment is enough because
# titles are unique within a search result page.
#
# IMPORTANT: For each ADD button we find the SMALLEST card-shaped ancestor
# (the first ancestor that contains an image) and check ONLY that card's
# text. Walking up to a grid-container ancestor would find every product
# title, which would cause us to click the wrong card's ADD button.
_CLICK_ADD_BY_TITLE_JS = r"""
(titleFragment) => {
  const isAddBtn = (el) => {
    if (!el) return false;
    const text = (el.textContent || '').trim();
    const upper = text.toUpperCase();
    if (upper === 'ADD' || upper === '+' || upper === 'ADD +' ||
        upper.startsWith('ADD ') || upper.startsWith('ADD+')) return true;
    if (upper === 'ADD TO CART' || upper === 'ADD TO BASKET') return true;
    const aria = (el.getAttribute && el.getAttribute('aria-label') || '').toLowerCase();
    if (aria.includes('add to cart') || aria.includes('add to basket') ||
        aria.includes('add item') || aria === 'add') return true;
    const dtid = (el.getAttribute && (el.getAttribute('data-testid') || el.getAttribute('data-test'))) || '';
    if (/(?:^|[-_])add(?:[-_]|$)/i.test(dtid) ||
        /add[-_]?(cart|basket|button|to)/i.test(dtid) ||
        /buttonpair[-_]?add/i.test(dtid)) return true;
    return false;
  };

  const buttons = Array.from(document.querySelectorAll(
    'button, [role="button"], div[data-testid], span[data-testid], div[aria-label], span[aria-label]'
  )).filter(isAddBtn);

  const lower = titleFragment.toLowerCase();
  for (const btn of buttons) {
    // Find the SMALLEST card-like ancestor — the first ancestor that
    // contains an image AND ≥20 chars of text. Anything tighter (the
    // image-only wrapper that holds the "+" overlay button) won't have
    // the title text; anything looser (the grid container) would contain
    // every product's title and cause wrong-card matches.
    let card = null;
    let el = btn.parentElement;
    for (let i = 0; i < 14 && el; i++) {
      const hasImg = !!el.querySelector('img, picture, source[srcset]');
      const textLen = (el.innerText || '').replace(/\s+/g, ' ').trim().length;
      if (hasImg && textLen >= 20) {
        card = el;
        break;
      }
      el = el.parentElement;
    }
    if (!card) continue;

    const cardText = (card.innerText || '').toLowerCase();
    if (cardText.includes(lower)) {
      try { btn.scrollIntoView({block: 'center'}); } catch (e) {}
      try { btn.click(); return true; } catch (e) {}
    }
  }
  return false;
}
"""


async def click_add_in_card_with_title(page: Page, title_fragment: str) -> bool:
    """Click the ADD button inside whichever product card contains ``title_fragment``."""
    try:
        return bool(await page.evaluate(_CLICK_ADD_BY_TITLE_JS, title_fragment))
    except Exception:
        return False


# JS: if a variant-picker modal is open (e.g. Instamart's "Choose pack"
# bottom-sheet that appears after clicking ADD on a product with multiple
# pack sizes / bundles), find and click the ADD button next to the variant
# best matching ``preferredPrice`` (most reliable signal) and/or
# ``preferredPack``.
#
# Why price-first? Instamart bundle modals show rows like:
#   1 ltr ×4   ₹540  ADD
#   1 ltr ×3   ₹405  ADD
#   1 ltr ×2   ₹270  ADD
#   1 ltr      ₹135  ADD
# Every row says "1 ltr"; only the price disambiguates them.
_SELECT_VARIANT_IN_MODAL_JS = r"""
(args) => {
  const preferredPack = (args && args.pack) || '';
  const preferredPrice = (args && typeof args.price === 'number') ? args.price : 0;

  const isAddBtn = (el) => {
    if (!el) return false;
    const text = (el.textContent || '').trim();
    const upper = text.toUpperCase();
    if (upper === 'ADD' || upper === '+' || upper === 'ADD +' ||
        upper.startsWith('ADD ') || upper.startsWith('ADD+')) return true;
    if (upper === 'ADD TO CART' || upper === 'ADD TO BASKET') return true;
    const aria = (el.getAttribute && el.getAttribute('aria-label') || '').toLowerCase();
    if (aria.includes('add to cart') || aria.includes('add to basket') ||
        aria.includes('add item') || aria === 'add') return true;
    const dtid = (el.getAttribute && (el.getAttribute('data-testid') || el.getAttribute('data-test'))) || '';
    if (/(?:^|[-_])add(?:[-_]|$)/i.test(dtid) ||
        /add[-_]?(cart|basket|button|to)/i.test(dtid) ||
        /buttonpair[-_]?add/i.test(dtid)) return true;
    return false;
  };

  // Find any visible modal-ish container.
  const candidates = Array.from(document.querySelectorAll(
    '[role="dialog"], [aria-modal="true"], [data-testid*="modal" i], ' +
    '[data-testid*="bottom-sheet" i], [data-testid*="variant" i], ' +
    '[data-testid*="pack" i], [class*="bottomSheet" i], [class*="modal" i], ' +
    '[class*="Drawer" i]'
  ));
  let modal = null;
  for (const c of candidates) {
    const r = c.getBoundingClientRect();
    if (r.width > 100 && r.height > 100 && c.offsetParent !== null) {
      modal = c; break;
    }
  }
  if (!modal) return { clicked: false, reason: 'no-modal' };

  const buttons = Array.from(modal.querySelectorAll(
    'button, [role="button"], div[data-testid], span[data-testid], div[aria-label], span[aria-label]'
  )).filter(isAddBtn);
  if (!buttons.length) return { clicked: false, reason: 'no-add-buttons-in-modal' };

  const tryClick = (btn) => {
    try { btn.scrollIntoView({block: 'center'}); } catch (e) {}
    try { btn.click(); return true; } catch (e) { return false; }
  };

  const normalize = (s) => (s || '').toLowerCase()
      .replace(/\s+/g, ' ')
      .replace(/litres?|liters?|ltr/g, 'l')
      .replace(/grams?/g, 'g')
      .trim();
  const pref = normalize(preferredPack);

  // For each ADD button, find the smallest enclosing "row" — first
  // ancestor that contains a price marker (₹ or bare integer < 100000).
  // Extract that row's price digits and pack hints.
  const ROW_LIMIT = 10;
  const rows = [];
  for (const btn of buttons) {
    let el = btn.parentElement;
    let row = null;
    for (let i = 0; i < ROW_LIMIT && el && el !== modal; i++) {
      const t = (el.innerText || '');
      if (/\u20b9\s*\d/.test(t) || /(^|\n)\s*\d{1,5}(\.\d{1,2})?\s*(\n|$)/.test(t)) {
        row = el; break;
      }
      el = el.parentElement;
    }
    if (!row) row = btn.parentElement || btn;
    const text = (row.innerText || '');

    // Extract the FIRST price (rupee or bare integer) from the row.
    let price = 0;
    const m1 = text.match(/\u20b9\s*([\d,]+(?:\.\d+)?)/);
    if (m1) {
      price = parseFloat(m1[1].replace(/,/g, ''));
    } else {
      // Bare integer line, ignoring small qty markers (×4, x12, etc.)
      const lines = text.split('\n').map(s => s.trim()).filter(Boolean);
      for (const ln of lines) {
        if (/^[xX×]\s*\d+$/.test(ln)) continue;             // ×4
        if (/\b(ml|g|kg|l|ltr|litre|liter|combo|pack|piece|pcs|mins?)\b/i.test(ln)) continue;
        const m = ln.match(/^\s*(\d{2,5}(?:\.\d{1,2})?)\s*$/);
        if (m) { price = parseFloat(m[1]); break; }
      }
    }

    rows.push({ btn, row, text: text.toLowerCase(), price });
  }

  // 1) Exact / near-exact price match wins.
  if (preferredPrice > 0) {
    rows.sort((a, b) => Math.abs(a.price - preferredPrice) - Math.abs(b.price - preferredPrice));
    const best = rows[0];
    if (best && best.price > 0 && Math.abs(best.price - preferredPrice) <= 1.0) {
      if (tryClick(best.btn)) return { clicked: true, matched: 'price', price: best.price };
    }
  }

  // 2) Pack-hint match (and prefer single-unit row if multiple match).
  if (pref) {
    const packMatches = rows.filter(r => r.text.includes(pref));
    // Prefer rows that DO NOT have a multiplier badge (×4, x3, etc.).
    const withoutMultiplier = packMatches.filter(r => !/[xX×]\s*\d/.test(r.text));
    const pool = withoutMultiplier.length ? withoutMultiplier : packMatches;
    if (pool.length) {
      // Pick the cheapest matching row.
      pool.sort((a, b) => (a.price || 1e9) - (b.price || 1e9));
      if (tryClick(pool[0].btn)) return { clicked: true, matched: 'pack', pack: preferredPack, price: pool[0].price };
    }
  }

  // 3) Cheapest non-zero-priced row (last resort).
  const priced = rows.filter(r => r.price > 0).sort((a, b) => a.price - b.price);
  if (priced.length && tryClick(priced[0].btn)) {
    return { clicked: true, matched: 'cheapest', price: priced[0].price };
  }

  // 4) Absolute fallback: first ADD button.
  if (tryClick(buttons[0])) return { clicked: true, matched: 'first' };
  return { clicked: false, reason: 'click-failed' };
}
"""


# Buttons inside a modal that, when clicked, finalize the selection
# (Instamart's "Item total: ₹X / Confirm" footer).
_CLICK_MODAL_CONFIRM_JS = r"""
() => {
  const modal = (() => {
    const cs = Array.from(document.querySelectorAll(
      '[role="dialog"], [aria-modal="true"], [data-testid*="modal" i], ' +
      '[data-testid*="bottom-sheet" i], [class*="bottomSheet" i], [class*="modal" i]'
    ));
    for (const c of cs) {
      const r = c.getBoundingClientRect();
      if (r.width > 100 && r.height > 100 && c.offsetParent !== null) return c;
    }
    return null;
  })();
  if (!modal) return false;
  const candidates = Array.from(modal.querySelectorAll('button, [role="button"]'));
  for (const b of candidates) {
    const t = (b.textContent || '').trim().toUpperCase();
    if (t === 'CONFIRM' || t === 'PROCEED' || t === 'DONE' || t === 'CONTINUE' ||
        t === 'GO TO CART' || t === 'PLACE ORDER') {
      try { b.click(); return true; } catch (e) {}
    }
  }
  return false;
}
"""


async def select_variant_in_modal(
    page: Page,
    preferred_pack: str | None = None,
    preferred_price: float | None = None,
    *,
    wait_ms: int = 2500,
    confirm_after: bool = True,
) -> dict:
    """If a variant-picker modal is open, click the ADD button matching the
    candidate's price (preferred) or pack size.

    If ``confirm_after`` is true and the modal is still visible after the
    variant click, also click any "Confirm"/"Done"/"Proceed" button.

    Returns a dict ``{clicked: bool, ...}``. Waits up to ``wait_ms`` for a
    modal to appear before giving up.
    """
    deadline = asyncio.get_event_loop().time() + wait_ms / 1000
    last: dict = {"clicked": False, "reason": "no-modal"}
    args = {"pack": preferred_pack or "", "price": float(preferred_price) if preferred_price else 0.0}
    while asyncio.get_event_loop().time() < deadline:
        try:
            result = await page.evaluate(_SELECT_VARIANT_IN_MODAL_JS, args)
        except Exception as exc:
            return {"clicked": False, "reason": f"eval-error: {exc}"}
        if result and result.get("clicked"):
            last = result
            break
        last = result or last
        if last.get("reason") and last.get("reason") != "no-modal":
            # Modal exists but we couldn't click — no point in retrying.
            return last
        await asyncio.sleep(0.2)

    if last.get("clicked") and confirm_after:
        await asyncio.sleep(0.6)
        try:
            confirmed = bool(await page.evaluate(_CLICK_MODAL_CONFIRM_JS))
            if confirmed:
                last["confirmed"] = True
        except Exception:
            pass
    return last
