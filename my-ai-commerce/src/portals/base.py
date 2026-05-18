"""Abstract base class every portal adapter must implement.

Each portal (Instamart / Zepto / BigBasket) has its own quirks (URLs, login
flow, search API vs DOM scrape, cart-page layout), but they all expose the
same six-method contract so the orchestrator can treat them uniformly.

A portal-specific ``locator`` string (a CSS selector, a product URL, an
internal product id) is opaque to callers — only the adapter that produced
a ``ProductCandidate`` knows how to act on its ``locator``.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import ClassVar

from playwright.async_api import BrowserContext, Page

from src.browser.session import SessionManager
from src.models import CartSummary, PortalName, ProductCandidate, ShoppingItem


class PortalUnavailable(Exception):
    """Raised when a portal can't be reached at all (Cloudflare block, network)."""


class PortalAdapter(ABC):
    name: ClassVar[PortalName]
    home_url: ClassVar[str]
    cart_url: ClassVar[str]

    def __init__(self, session: SessionManager, *, log: logging.Logger | None = None):
        self.session = session
        self.log = log or logging.getLogger(f"portal.{self.name}")
        self._page: Page | None = None
        self._context: BrowserContext | None = None

    async def context(self) -> BrowserContext:
        if self._context is None:
            self._context = await self.session.get_context(self.name)
        return self._context

    async def page(self) -> Page:
        if self._page is None or self._page.is_closed():
            ctx = await self.context()
            self._page = await ctx.new_page()
        return self._page

    async def close(self) -> None:
        if self._page and not self._page.is_closed():
            await self._page.close()
        self._page = None

    # ------------------------------------------------------------------ #
    #  Methods every adapter must implement                              #
    # ------------------------------------------------------------------ #
    @abstractmethod
    async def ensure_logged_in(self) -> None:
        """Open the home page; if the user isn't logged in, prompt them
        interactively and wait for them to finish (OTP)."""

    @abstractmethod
    async def ensure_location(self) -> None:
        """Confirm the delivery pincode/location is set; prompt if not."""

    @abstractmethod
    async def search(self, item: ShoppingItem) -> list[ProductCandidate]:
        """Search the portal and return up to ~12 candidate products."""

    @abstractmethod
    async def add_to_cart(self, candidate: ProductCandidate) -> bool:
        """Add the chosen candidate to the cart. Return True on success."""

    @abstractmethod
    async def read_cart(self) -> CartSummary:
        """Open the cart page and scrape totals + line items."""

    @abstractmethod
    async def clear_cart(self) -> None:
        """Empty the cart so the run starts from a clean slate."""

    # ------------------------------------------------------------------ #
    #  Optional hooks                                                     #
    # ------------------------------------------------------------------ #
    async def verify_setup(self, probe_term: str = "milk") -> int:
        """Probe search to confirm login+location actually work.

        Returns the number of candidates found. 0 means setup is broken even
        though :meth:`ensure_logged_in` and :meth:`ensure_location` returned
        without raising — usually because location wasn't really persisted, or
        store-id resolution returned an unexpected shape.
        """
        from src.models import ShoppingItem  # local import to avoid cycles

        probe = ShoppingItem(raw=probe_term, name=probe_term, quantity=1, unit="pcs")
        try:
            results = await self.search(probe)
        except Exception as exc:
            self.log.warning("verify_setup search failed: %s", exc)
            return 0
        return len(results)
