from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models import (
    CartSummary,
    ComparisonReport,
    MatchedProduct,
    ProductCandidate,
    ShoppingItem,
)


def test_shopping_item_basic():
    item = ShoppingItem(raw="2L milk", name="milk", quantity=2, unit="L")
    assert item.name == "milk"
    assert item.quantity == 2.0


def test_shopping_item_quantity_must_be_positive():
    with pytest.raises(ValidationError):
        ShoppingItem(raw="0 milk", name="milk", quantity=0, unit="L")


def test_product_candidate_discount():
    c = ProductCandidate(
        title="Amul Toned Milk 1 L",
        pack_size="1 L",
        price=60.0,
        mrp=75.0,
        locator="button[data-id='1']",
    )
    assert c.discount_pct == 20.0


def test_product_candidate_no_discount_when_mrp_missing():
    c = ProductCandidate(title="x", pack_size="1 L", price=60.0, locator="x")
    assert c.discount_pct is None


def test_cart_summary_added_failed_counts():
    item = ShoppingItem(raw="milk", name="milk", quantity=1, unit="L")
    matched_ok = MatchedProduct(
        title="t", pack_size="1 L", price=60, locator="x",
        requested=item, confidence=0.9, reason="ok", added_to_cart=True,
    )
    matched_fail = MatchedProduct(
        title="t2", pack_size="1 L", price=60, locator="x",
        requested=item, confidence=0.9, reason="ok", added_to_cart=False,
        add_error="button not found",
    )
    cart = CartSummary(
        portal="zepto",
        items=[matched_ok, matched_fail],
        subtotal=120,
        grand_total=140,
    )
    assert cart.items_added == 1
    assert cart.items_failed == 1


def test_comparison_report_picks_cheapest():
    item = ShoppingItem(raw="milk", name="milk", quantity=1, unit="L")
    a = CartSummary(portal="zepto", subtotal=200, grand_total=220)
    b = CartSummary(portal="instamart", subtotal=180, grand_total=210)
    c = CartSummary(portal="bigbasket", subtotal=190, grand_total=999, error="blocked")
    report = ComparisonReport(
        shopping_list=[item], carts=[a, b, c], delivery_pincode="560001"
    )
    assert report.cheapest_portal == "instamart"
    assert len(report.successful_carts) == 2


def test_comparison_report_rejects_duplicate_portals():
    a = CartSummary(portal="zepto", subtotal=100, grand_total=110)
    b = CartSummary(portal="zepto", subtotal=100, grand_total=110)
    with pytest.raises(ValidationError):
        ComparisonReport(shopping_list=[], carts=[a, b], delivery_pincode="560001")


def test_comparison_report_no_successful_carts():
    a = CartSummary(portal="zepto", subtotal=0, grand_total=0, error="blocked")
    report = ComparisonReport(shopping_list=[], carts=[a], delivery_pincode="560001")
    assert report.cheapest_portal is None
