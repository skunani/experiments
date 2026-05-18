"""Reporter tests — render HTML and CLI table without exploding."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from src.models import CartSummary, ComparisonReport, MatchedProduct, ShoppingItem
from src.report import print_cli_report, save_html_report


def _make_report(tmp_path):
    item = ShoppingItem(raw="2L milk", name="milk", quantity=2, unit="L")
    matched = MatchedProduct(
        title="Amul Toned Milk 1 L", brand="Amul", pack_size="1 L",
        price=60.0, mrp=75.0, locator="x",
        requested=item, confidence=0.92, reason="exact match", added_to_cart=True,
    )
    matched_low = MatchedProduct(
        title="Some Other Milk", pack_size="1 L",
        price=70.0, locator="y",
        requested=item, confidence=0.3, reason="weak", added_to_cart=False,
        add_error="button missing",
    )
    a = CartSummary(portal="zepto", items=[matched], subtotal=120, delivery_fee=20, grand_total=140)
    b = CartSummary(portal="instamart", items=[matched_low], subtotal=140, delivery_fee=10, grand_total=160)
    c = CartSummary(portal="bigbasket", items=[], subtotal=0, grand_total=0, error="Cloudflare block")
    return ComparisonReport(
        shopping_list=[item], carts=[a, b, c], delivery_pincode="560001"
    )


def test_print_cli_runs(tmp_path, capsys):
    report = _make_report(tmp_path)
    buffer = StringIO()
    console = Console(file=buffer, width=160, record=True, force_terminal=False)
    print_cli_report(report, console=console)
    out = buffer.getvalue()
    assert "zepto" in out
    assert "Cheapest portal: zepto" in out
    assert "Cloudflare block" in out


def test_save_html(tmp_path):
    report = _make_report(tmp_path)
    out = save_html_report(report, dest_dir=tmp_path)
    assert out.exists()
    html = out.read_text(encoding="utf-8")
    assert "zepto" in html
    assert "winner" in html  # CSS class for cheapest
    assert "Cloudflare" in html
    assert "Amul Toned Milk" in html
    assert "button missing" in html
