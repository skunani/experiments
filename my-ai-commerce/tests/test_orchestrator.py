"""End-to-end orchestrator test using a fake adapter (no network, no LLM)."""

from __future__ import annotations

import asyncio

import pytest

from src import orchestrator
from src.models import CartSummary, ProductCandidate, ShoppingItem
from src.portals.base import PortalAdapter, PortalUnavailable


class FakeAdapter(PortalAdapter):
    """Configurable fake portal — drives the orchestrator without real I/O."""

    def __init__(self, name: str, *, blocked: bool = False, fail_item: str | None = None,
                 cart_total: float = 100.0):
        self.name = name  # type: ignore[assignment]
        self.home_url = f"https://example.com/{name}"
        self.cart_url = f"https://example.com/{name}/cart"
        self.blocked = blocked
        self.fail_item = fail_item
        self.cart_total = cart_total
        self.calls: list[str] = []

    async def ensure_logged_in(self) -> None:
        self.calls.append("login")
        if self.blocked:
            raise PortalUnavailable(f"{self.name} blocked")

    async def ensure_location(self) -> None:
        self.calls.append("location")

    async def clear_cart(self) -> None:
        self.calls.append("clear")

    async def search(self, item: ShoppingItem) -> list[ProductCandidate]:
        self.calls.append(f"search:{item.name}")
        if item.name == self.fail_item:
            return []
        return [
            ProductCandidate(title=f"{item.name} pack", pack_size=f"{item.quantity}{item.unit}",
                             price=50.0, locator=f"#{item.name}"),
            ProductCandidate(title=f"{item.name} alt", pack_size=f"{item.quantity}{item.unit}",
                             price=60.0, locator=f"#{item.name}-alt"),
        ]

    async def add_to_cart(self, candidate: ProductCandidate) -> bool:
        self.calls.append(f"add:{candidate.title}")
        return True

    async def read_cart(self) -> CartSummary:
        self.calls.append("read_cart")
        return CartSummary(
            portal=self.name,  # type: ignore[arg-type]
            subtotal=self.cart_total - 10,
            delivery_fee=10,
            grand_total=self.cart_total,
            cart_url=self.cart_url,
        )


def fake_match_llm(**_kw):
    """Always pick the first candidate."""
    return {"chosen_index": 0, "confidence": 0.9, "reason": "first"}


@pytest.fixture
def items():
    return [
        ShoppingItem(raw="2L milk", name="milk", quantity=2, unit="L"),
        ShoppingItem(raw="1kg atta", name="atta", quantity=1, unit="kg"),
    ]


def test_run_comparison_happy_path(monkeypatch, items):
    fakes = [
        FakeAdapter("zepto", cart_total=200),
        FakeAdapter("instamart", cart_total=180),
        FakeAdapter("bigbasket", cart_total=220),
    ]

    # Patch the LLM so no GITHUB_TOKEN is needed.
    monkeypatch.setattr("src.orchestrator.match_product",
                        lambda item, cands: __import__("src.llm.match_product", fromlist=["match_product"]).match_product(item, cands, llm=fake_match_llm))
    # Stub _build_adapters and SessionManager so we don't launch real browsers.
    monkeypatch.setattr(orchestrator, "_build_adapters", lambda session, names: [f for f in fakes if f.name in names])

    class DummySession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
    monkeypatch.setattr(orchestrator, "SessionManager", lambda **kw: DummySession())

    report = asyncio.run(orchestrator.run_comparison(
        items=items,
        portal_names=["zepto", "instamart", "bigbasket"],
        do_clear_cart=True,
    ))

    assert len(report.carts) == 3
    assert report.cheapest_portal == "instamart"
    assert all(c.items_added == 2 for c in report.carts)
    # Each adapter saw login → location → clear → search/add per item → read_cart
    for fa in fakes:
        assert "login" in fa.calls
        assert "location" in fa.calls
        assert "clear" in fa.calls
        assert "read_cart" in fa.calls
        assert "search:milk" in fa.calls
        assert "search:atta" in fa.calls


def test_run_comparison_skips_blocked_portal(monkeypatch, items):
    fakes = [
        FakeAdapter("zepto", cart_total=200),
        FakeAdapter("bigbasket", blocked=True),
    ]
    monkeypatch.setattr("src.orchestrator.match_product",
                        lambda item, cands: __import__("src.llm.match_product", fromlist=["match_product"]).match_product(item, cands, llm=fake_match_llm))
    monkeypatch.setattr(orchestrator, "_build_adapters", lambda session, names: fakes)
    class DummySession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
    monkeypatch.setattr(orchestrator, "SessionManager", lambda **kw: DummySession())

    report = asyncio.run(orchestrator.run_comparison(
        items=items,
        portal_names=["zepto", "bigbasket"],
    ))

    bb = next(c for c in report.carts if c.portal == "bigbasket")
    z = next(c for c in report.carts if c.portal == "zepto")
    assert bb.error and "blocked" in bb.error
    assert z.error is None
    assert report.cheapest_portal == "zepto"


def test_run_comparison_records_no_match(monkeypatch, items):
    fake = FakeAdapter("zepto", fail_item="atta", cart_total=120)
    monkeypatch.setattr("src.orchestrator.match_product",
                        lambda item, cands: __import__("src.llm.match_product", fromlist=["match_product"]).match_product(item, cands, llm=fake_match_llm))
    monkeypatch.setattr(orchestrator, "_build_adapters", lambda session, names: [fake])
    class DummySession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
    monkeypatch.setattr(orchestrator, "SessionManager", lambda **kw: DummySession())

    report = asyncio.run(orchestrator.run_comparison(
        items=items,
        portal_names=["zepto"],
    ))
    cart = report.carts[0]
    assert cart.items_added == 1  # milk added, atta failed
    assert cart.items_failed == 1
    failed = [m for m in cart.items if not m.added_to_cart][0]
    assert "no search results" in (failed.add_error or "")
