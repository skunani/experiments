from __future__ import annotations

import pytest

from src.llm.match_product import match_product
from src.models import ProductCandidate, ShoppingItem


def _candidate(title, price=50.0, brand=None, pack="1 L", in_stock=True):
    return ProductCandidate(
        title=title, brand=brand, pack_size=pack, price=price,
        in_stock=in_stock, locator=f"button[data-title='{title}']",
    )


def fake_llm(chosen_index: int, confidence: float = 0.9, reason: str = "best fit"):
    def _llm(**_kw):
        return {"chosen_index": chosen_index, "confidence": confidence, "reason": reason}
    return _llm


@pytest.fixture
def milk_item():
    return ShoppingItem(raw="2L milk", name="milk", quantity=2, unit="L")


def test_match_basic(milk_item):
    candidates = [
        _candidate("Hershey's Chocolate Milk 250 ml", price=40),
        _candidate("Amul Toned Milk 1 L", brand="Amul", price=60),
        _candidate("Nestle A+ Milk 500 ml", price=35),
    ]
    chosen = match_product(milk_item, candidates, llm=fake_llm(1, 0.92, "amul 1L plain milk"))
    assert chosen is not None
    assert chosen.title == "Amul Toned Milk 1 L"
    assert chosen.brand == "Amul"
    assert chosen.requested == milk_item
    assert chosen.confidence == 0.92
    assert chosen.added_to_cart is False


def test_match_returns_none_for_empty_candidates(milk_item):
    assert match_product(milk_item, [], llm=fake_llm(0)) is None


def test_match_returns_none_when_llm_says_no_match(milk_item):
    candidates = [_candidate("Cookies 200 g")]
    result = match_product(milk_item, candidates, llm=fake_llm(-1, 0.0, "no milk in candidates"))
    assert result is None


def test_match_returns_none_when_index_out_of_range(milk_item):
    candidates = [_candidate("Amul Toned Milk 1 L")]
    result = match_product(milk_item, candidates, llm=fake_llm(99, 0.5))
    assert result is None


def test_match_clamps_confidence(milk_item):
    candidates = [_candidate("Amul Toned Milk 1 L")]
    result = match_product(milk_item, candidates, llm=fake_llm(0, 1.5, "ok"))
    assert result is not None
    assert result.confidence == 1.0

    result = match_product(milk_item, candidates, llm=fake_llm(0, -0.3, "ok"))
    assert result is not None
    assert result.confidence == 0.0


def test_match_rejects_non_int_chosen_index(milk_item):
    candidates = [_candidate("Amul Toned Milk 1 L")]
    bad = lambda **_kw: {"chosen_index": "first", "confidence": 0.9, "reason": "x"}
    with pytest.raises(RuntimeError, match="chosen_index"):
        match_product(milk_item, candidates, llm=bad)


def test_match_default_reason_when_missing(milk_item):
    candidates = [_candidate("Amul Toned Milk 1 L")]
    bare = lambda **_kw: {"chosen_index": 0, "confidence": 0.5}
    result = match_product(milk_item, candidates, llm=bare)
    assert result is not None
    assert result.reason == "(no reason given)"
