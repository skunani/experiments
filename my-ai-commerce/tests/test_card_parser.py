"""Tests for the generic product-card text parser."""

from src.browser.utils import parse_card_text


def test_parse_picks_real_title_over_discount_badge():
    text = "\n".join([
        "52% OFF",
        "Aashirvaad Whole Wheat Atta Multigrains",
        "1 kg - Pouch",
        "₹51",
        "₹105",
        "ADD",
    ])
    out = parse_card_text(text)
    assert "Aashirvaad" in out["title"]
    assert "OFF" not in out["title"]
    assert out["price"] == 51.0
    assert out["mrp"] == 105.0
    assert "1 kg" in out["pack_size"]


def test_parse_picks_longest_meaningful_line():
    text = "\n".join([
        "30 mins",
        "Best Seller",
        "Nandini Standardized Fresh Milk",
        "1 pack (500 ml)",
        "₹27",
        "ADD",
    ])
    out = parse_card_text(text)
    assert out["title"] == "Nandini Standardized Fresh Milk"
    assert "500 ml" in out["pack_size"]
    assert out["price"] == 27.0


def test_parse_uses_title_hint_when_useful():
    out = parse_card_text("Some\nblob\n₹99\nADD", title_hint="Heritage Toned Fresh Milk")
    assert out["title"] == "Heritage Toned Fresh Milk"


def test_parse_ignores_useless_hint():
    out = parse_card_text(
        "52% OFF\nAmul Gold Full Cream Milk Pouch\n500 ml\n₹35",
        title_hint="ADD",
    )
    # Hint is junk → fall back to longest title-like line
    assert "Amul" in out["title"]


def test_parse_handles_no_prices():
    out = parse_card_text("Out of stock product\nNo deliveries")
    assert out["price"] == 0.0
    assert out["mrp"] is None


def test_parse_skips_rating_and_review_count():
    text = "\n".join([
        "4.5 ★",
        "(1.2K+)",
        "Aashirvaad Atta",
        "5 kg",
        "₹250",
    ])
    out = parse_card_text(text)
    assert out["title"] == "Aashirvaad Atta"


def test_parse_instamart_card_without_rupee_glyph():
    # Real Instamart card text — the rupee glyph is rendered via a CSS
    # ::before pseudo-element so innerText returns only the digits.
    text = "\n".join([
        "Previously Bought",
        "13 MINS",
        "Country Delight Cow Milk",
        "450 ml",
        "4% OFF",
        "46",
        "48",
    ])
    out = parse_card_text(text)
    assert out["title"] == "Country Delight Cow Milk"
    assert "450 ml" in out["pack_size"]
    assert out["price"] == 46.0
    assert out["mrp"] == 48.0


def test_parse_instamart_card_no_discount():
    text = "\n".join([
        "13 MINS",
        "Amul Gold Pasteurised Full Cream Milk",
        "Rich and creamy full-fat milk",
        "500 ml",
        "37",
    ])
    out = parse_card_text(text)
    assert "Amul Gold" in out["title"]
    assert "500 ml" in out["pack_size"]
    assert out["price"] == 37.0
    assert out["mrp"] is None


def test_parse_instamart_combo_card():
    text = "\n".join([
        "13 MINS",
        "Akshayakalpa Organic High Protein Milk 250ml and "
            "Akshayakalpa Organic Malai Paneer 200g",
        "1 Combo",
        "1% OFF",
        "241",
        "245",
    ])
    out = parse_card_text(text)
    assert "Akshayakalpa" in out["title"]
    assert out["price"] == 241.0
    assert out["mrp"] == 245.0


def test_parse_does_not_pick_pack_digits_as_price():
    # Tricky: "500" by itself isn't a price line — this card has no price.
    text = "\n".join([
        "13 MINS",
        "Some Product Name Here",
        "500 ml",
    ])
    out = parse_card_text(text)
    assert out["price"] == 0.0
    assert out["mrp"] is None
