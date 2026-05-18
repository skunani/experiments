"""End-to-end pipeline: parsed list → matched carts on every portal."""

from __future__ import annotations

import asyncio
import logging
from typing import Iterable

from src import config
from src.browser.session import SessionManager
from src.llm.match_product import match_product
from src.models import (
    CartSummary,
    ComparisonReport,
    MatchedProduct,
    ShoppingItem,
)
from src.portals.base import PortalAdapter, PortalUnavailable
from src.portals.bigbasket import BigBasketAdapter
from src.portals.instamart import InstamartAdapter
from src.portals.zepto import ZeptoAdapter

log = logging.getLogger("orchestrator")

ADAPTER_REGISTRY: dict[str, type[PortalAdapter]] = {
    "zepto": ZeptoAdapter,
    "instamart": InstamartAdapter,
    "bigbasket": BigBasketAdapter,
}


def _build_adapters(
    session: SessionManager, portal_names: Iterable[str]
) -> list[PortalAdapter]:
    out: list[PortalAdapter] = []
    for name in portal_names:
        cls = ADAPTER_REGISTRY.get(name)
        if cls is None:
            raise ValueError(f"Unknown portal {name!r}; known: {list(ADAPTER_REGISTRY)}")
        out.append(cls(session))
    return out


def _failed_match(item: ShoppingItem, reason: str) -> MatchedProduct:
    """Build a placeholder MatchedProduct for a failed search/match."""
    return MatchedProduct(
        title=f"(no match for '{item.raw}')",
        pack_size="-",
        price=0.0,
        locator="",
        requested=item,
        confidence=0.0,
        reason=reason,
        added_to_cart=False,
        add_error=reason,
    )


async def _setup_portal(
    adapter: PortalAdapter, *, do_clear_cart: bool, skip_verify: bool = False
) -> str | None:
    """Run login + location + verification + optional cart-clear.

    Returns an error string (used as the cart's `error` field) or None on success.
    """
    try:
        await adapter.ensure_logged_in()
        await adapter.ensure_location()

        # Verification probe: does a real search return any products?
        # This is the single biggest source of "all 0 results" runs.
        if not skip_verify:
            for attempt in range(2):
                hits = await adapter.verify_setup("milk")
                if hits > 0:
                    log.info(
                        "[%s] setup verified — search probe returned %d products",
                        adapter.name, hits,
                    )
                    break
                # Failed — interactively prompt the user to fix it manually.
                msg = (
                    f"\n  ⚠️  [{adapter.name}] Setup looks broken — search for 'milk' returned 0 products.\n"
                    f"      In the {adapter.name} browser window, please:\n"
                    f"        1. Make sure you are logged in (phone OTP).\n"
                    f"        2. Make sure your delivery location/pincode is set\n"
                    f"           (you should see grocery products on the home page).\n"
                    f"        3. Try a manual search to confirm products show up.\n"
                    f"      Then press Enter HERE to retry the probe..."
                )
                print(msg, flush=True)
                await asyncio.to_thread(input)
                if attempt == 1:
                    return (
                        "setup verification failed — search probe returned 0 results "
                        "after retry; check that login + delivery location are set"
                    )

        if do_clear_cart:
            try:
                await adapter.clear_cart()
            except Exception as exc:
                log.warning("clear_cart on %s failed: %s", adapter.name, exc)
        return None
    except PortalUnavailable as exc:
        log.warning("Portal %s unavailable: %s", adapter.name, exc)
        return str(exc)
    except Exception as exc:
        log.exception("Setup failed for %s", adapter.name)
        return f"setup error: {exc}"


async def _shop_portal(
    adapter: PortalAdapter,
    items: list[ShoppingItem],
    *,
    review: bool,
    confidence_floor: float,
    progress=None,
    debug_screenshots: bool = False,
) -> CartSummary:
    matched: list[MatchedProduct] = []
    for item in items:
        if progress:
            progress(adapter.name, item)
        try:
            candidates = await adapter.search(item)
        except Exception as exc:
            matched.append(_failed_match(item, f"search error: {exc}"))
            continue

        if debug_screenshots:
            try:
                from src.browser.utils import screenshot
                page = await adapter.page()
                shot = await screenshot(
                    page,
                    config.REPORTS_DIR / "_latest" / "search_debug",
                    f"{adapter.name}_search_{item.name}",
                )
                log.info("debug screenshot: %s (got %d candidates)", shot, len(candidates))
            except Exception as exc:
                log.warning("debug screenshot failed: %s", exc)

        if not candidates:
            matched.append(_failed_match(item, "no search results"))
            continue

        try:
            pick = match_product(item, candidates)
        except Exception as exc:
            matched.append(_failed_match(item, f"LLM match error: {exc}"))
            continue

        if pick is None:
            matched.append(_failed_match(item, "no candidate was a good match"))
            continue

        if review:
            ok = await asyncio.to_thread(
                _confirm_pick, adapter.name, pick
            )
            if not ok:
                pick.added_to_cart = False
                pick.add_error = "skipped by user in --review"
                matched.append(pick)
                continue

        if pick.confidence < confidence_floor:
            log.warning(
                "[%s] LOW CONFIDENCE (%.2f) for %r → %r",
                adapter.name, pick.confidence, item.raw, pick.title,
            )

        try:
            ok = await adapter.add_to_cart(pick)
            pick.added_to_cart = ok
            if not ok:
                # Deterministic click failed — try the LLM-driven fallback
                # which inspects clickable elements on the page and asks
                # the model to pick the right ADD button. Then re-verify.
                ok = await _ai_add_fallback(adapter, pick)
                pick.added_to_cart = ok
                if not ok:
                    pick.add_error = "add-to-cart click did not succeed (AI fallback also failed)"
        except Exception as exc:
            pick.added_to_cart = False
            pick.add_error = f"add-to-cart exception: {exc}"
        matched.append(pick)

    try:
        cart = await adapter.read_cart()
        cart.items = matched
        return cart
    except Exception as exc:
        log.exception("read_cart failed for %s", adapter.name)
        return CartSummary(
            portal=adapter.name,  # type: ignore[arg-type]
            items=matched,
            subtotal=0.0,
            grand_total=0.0,
            error=f"read_cart failed: {exc}",
        )


async def _ai_add_fallback(adapter: PortalAdapter, pick: MatchedProduct) -> bool:
    """When deterministic add_to_cart fails, ask the LLM to identify the ADD
    button on the current page and click it via mouse coordinates.

    Also handles a variant-picker modal afterwards if Instamart shows one.
    Best-effort: returns True if a click was issued AND a follow-up sanity
    check is plausible (we don't strictly verify cart-count change, since
    that would require portal-specific logic — the user will see in the
    final report whether the totals reflect the items).
    """
    try:
        from src.browser.utils import select_variant_in_modal
        from src.llm.find_button import click_add_button_with_ai
        page = await adapter.page()
        clicked = await click_add_button_with_ai(page, pick)
        if not clicked:
            return False
        # Variant modal handling (Instamart). Harmless on portals that don't
        # show one — select_variant_in_modal returns reason='no-modal' fast.
        try:
            await select_variant_in_modal(
                page,
                preferred_pack=pick.pack_size,
                preferred_price=pick.price if pick.price > 0 else None,
                wait_ms=2500,
                confirm_after=True,
            )
        except Exception:
            pass
        return True
    except Exception as exc:
        log.warning("[%s] AI fallback failed: %s", adapter.name, exc)
        return False


def _confirm_pick(portal: str, pick: MatchedProduct) -> bool:
    """Synchronous prompt for --review mode."""
    print(
        f"\n  [{portal}] '{pick.requested.raw}' →  {pick.title} | "
        f"{pick.pack_size} | ₹{pick.price:.2f} | conf={pick.confidence:.2f}"
    )
    print(f"      reason: {pick.reason}")
    while True:
        answer = input("      add to cart? [Y/n]: ").strip().lower()
        if answer in ("", "y", "yes"):
            return True
        if answer in ("n", "no"):
            return False


async def run_comparison(
    items: list[ShoppingItem],
    portal_names: list[str],
    *,
    headless: bool | None = None,
    do_clear_cart: bool = True,
    review: bool = False,
    confidence_floor: float = 0.5,
    progress=None,
    session: SessionManager | None = None,
    debug_screenshots: bool = False,
    skip_verify: bool = False,
) -> ComparisonReport:
    """Run the full pipeline and return a report.

    If ``session`` is provided, the caller owns its lifecycle (so they can keep
    browsers open after the run). Otherwise a fresh one is created and closed.
    """
    config.ensure_dirs()
    owned_session = session is None
    if owned_session:
        session = await SessionManager(headless=headless).__aenter__()
    try:
        adapters = _build_adapters(session, portal_names)

        # Setup is sequential — interactive login prompts can't overlap.
        setup_errors: dict[str, str | None] = {}
        for ad in adapters:
            print(f"\n=== Setting up {ad.name} ===", flush=True)
            setup_errors[ad.name] = await _setup_portal(
                ad, do_clear_cart=do_clear_cart, skip_verify=skip_verify,
            )

        # Shopping is parallel across portals (sequential within each).
        # …UNLESS --review is on, in which case we serialize portals so the
        # interactive add-to-cart prompts don't fight over stdin (Windows
        # actually crashes Python when two asyncio.to_thread(input) calls
        # are live at once).
        async def _shop_or_skip(ad: PortalAdapter) -> CartSummary:
            err = setup_errors[ad.name]
            if err is not None:
                return CartSummary(
                    portal=ad.name,  # type: ignore[arg-type]
                    items=[],
                    subtotal=0.0,
                    grand_total=0.0,
                    error=err,
                )
            return await _shop_portal(
                ad, items,
                review=review,
                confidence_floor=confidence_floor,
                progress=progress,
                debug_screenshots=debug_screenshots,
            )

        if review:
            carts: list[CartSummary] = []
            for ad in adapters:
                carts.append(await _shop_or_skip(ad))
        else:
            carts = list(await asyncio.gather(*(_shop_or_skip(a) for a in adapters)))
    finally:
        if owned_session and session is not None:
            await session.__aexit__(None, None, None)

    return ComparisonReport(
        shopping_list=items,
        carts=list(carts),
        delivery_pincode=config.DELIVERY_PINCODE,
    )
