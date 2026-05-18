from __future__ import annotations

import pytest

from src.llm.parse_list import parse_shopping_list
from src.models import ShoppingItem


def fake_llm(items: list[dict]):
    """Build a fake `llm` callable that always returns a fixed items payload."""
    def _llm(*, system: str, user: str, payload_for_cache=None):
        return {"items": items}
    return _llm


def test_parse_basic_single_item():
    fake = fake_llm([
        {"raw": "2L milk", "name": "milk", "quantity": 2, "unit": "L", "notes": None},
    ])
    items = parse_shopping_list("2L milk", llm=fake)
    assert len(items) == 1
    assert items[0] == ShoppingItem(raw="2L milk", name="milk", quantity=2, unit="L")


def test_parse_multiple_items_with_notes():
    fake = fake_llm([
        {"raw": "2L milk", "name": "milk", "quantity": 2, "unit": "L", "notes": None},
        {"raw": "1kg amul atta", "name": "atta", "quantity": 1, "unit": "kg",
         "notes": "amul"},
        {"raw": "6 eggs", "name": "egg", "quantity": 6, "unit": "pcs", "notes": None},
    ])
    items = parse_shopping_list("2L milk, 1kg amul atta, 6 eggs", llm=fake)
    assert len(items) == 3
    assert items[1].notes == "amul"
    assert items[2].unit == "pcs"


def test_parse_empty_text_returns_empty_list_without_llm_call():
    called = False
    def _llm(**kw):
        nonlocal called
        called = True
        return {"items": []}
    assert parse_shopping_list("   ", llm=_llm) == []
    assert called is False


def test_parse_rejects_non_list_items():
    bad = lambda **kw: {"items": "not a list"}
    with pytest.raises(RuntimeError, match="non-list"):
        parse_shopping_list("milk", llm=bad)


def test_parse_validates_each_item():
    fake = fake_llm([
        {"raw": "0 milk", "name": "milk", "quantity": 0, "unit": "L", "notes": None},
    ])
    with pytest.raises(Exception):  # pydantic ValidationError
        parse_shopping_list("0 milk", llm=fake)
