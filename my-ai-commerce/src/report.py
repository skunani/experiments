"""Reporter: pretty CLI output + saved HTML report."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from jinja2 import Template
from rich.console import Console
from rich.table import Table

from src import config
from src.models import ComparisonReport

HTML_TEMPLATE = Template(
    """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Grocery comparison — {{ report.generated_at.strftime('%Y-%m-%d %H:%M') }}</title>
<style>
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; margin: 2rem auto; max-width: 1200px; color:#222; }
  h1 { margin-bottom: 0.2rem; }
  .meta { color:#666; margin-bottom: 1.5rem; }
  .totals { display: grid; grid-template-columns: repeat({{ report.carts | length }}, 1fr); gap: 1rem; margin: 1.5rem 0; }
  .card { border: 1px solid #ddd; border-radius: 8px; padding: 1rem; }
  .card.winner { border-color: #2e7d32; box-shadow: 0 0 0 2px #2e7d3233; }
  .card.error { border-color: #b00020; background: #fff4f4; }
  .card h2 { margin: 0 0 .5rem; text-transform: capitalize; }
  .grand { font-size: 1.6rem; font-weight: 700; }
  .winner-badge { background: #2e7d32; color: white; padding: 2px 8px; border-radius: 4px; font-size: .8rem; margin-left: 8px; }
  table { border-collapse: collapse; width: 100%; margin: 0.5rem 0 2rem; }
  th, td { border-bottom: 1px solid #eee; padding: 6px 8px; text-align: left; vertical-align: top; }
  th { background: #fafafa; font-weight: 600; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  .low-conf { color: #b07000; font-weight: 600; }
  .err { color: #b00020; }
  .shot { max-width: 100%; border: 1px solid #ddd; margin-top: .5rem; }
  details { margin-top: 1rem; }
  summary { cursor: pointer; font-weight: 600; }
</style>
</head>
<body>
<h1>Grocery comparison</h1>
<p class="meta">
  {{ report.generated_at.strftime('%Y-%m-%d %H:%M') }} ·
  pincode {{ report.delivery_pincode }} ·
  {{ report.shopping_list | length }} items
  {% if report.cheapest_portal %}· winner: <strong>{{ report.cheapest_portal }}</strong>{% endif %}
</p>

<h2>Totals</h2>
<div class="totals">
{% for c in report.carts %}
  <div class="card {% if c.portal == report.cheapest_portal %}winner{% endif %} {% if c.error %}error{% endif %}">
    <h2>{{ c.portal }}{% if c.portal == report.cheapest_portal %}<span class="winner-badge">cheapest</span>{% endif %}</h2>
    {% if c.error %}
      <div class="err">⚠ {{ c.error }}</div>
    {% else %}
      <div class="grand">₹ {{ "%.2f"|format(c.grand_total) }}</div>
      <div>subtotal ₹{{ "%.2f"|format(c.subtotal) }} · delivery ₹{{ "%.2f"|format(c.delivery_fee) }} · handling ₹{{ "%.2f"|format(c.handling_fee) }}{% if c.discount %} · −₹{{ "%.2f"|format(c.discount) }}{% endif %}</div>
      <div>{{ c.items_added }}/{{ c.items | length }} items added</div>
      {% if c.cart_url %}<div><a href="{{ c.cart_url }}" target="_blank">Open cart →</a></div>{% endif %}
    {% endif %}
  </div>
{% endfor %}
</div>

<h2>Per-item breakdown</h2>
{% for c in report.carts %}
  <h3 style="text-transform: capitalize">{{ c.portal }}{% if c.error %} <span class="err">— {{ c.error }}</span>{% endif %}</h3>
  {% if not c.error %}
  <table>
    <thead><tr>
      <th>Requested</th><th>Matched</th><th>Pack</th>
      <th class="num">Price</th><th class="num">MRP</th>
      <th class="num">Confidence</th><th>In cart</th>
    </tr></thead>
    <tbody>
      {% for m in c.items %}
      <tr>
        <td>{{ m.requested.raw }}</td>
        <td>{{ m.title }}{% if m.brand %} <em>({{ m.brand }})</em>{% endif %}<br>
            <small>{{ m.reason }}</small>
            {% if m.add_error %}<br><span class="err">{{ m.add_error }}</span>{% endif %}
        </td>
        <td>{{ m.pack_size }}</td>
        <td class="num">₹ {{ "%.2f"|format(m.price) }}</td>
        <td class="num">{% if m.mrp %}₹ {{ "%.2f"|format(m.mrp) }}{% else %}—{% endif %}</td>
        <td class="num {% if m.confidence < 0.5 %}low-conf{% endif %}">{{ "%.2f"|format(m.confidence) }}</td>
        <td>{% if m.added_to_cart %}✅{% else %}❌{% endif %}</td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}
  {% if c.screenshot_path %}
    <details><summary>Cart screenshot</summary>
      <img class="shot" src="{{ c.screenshot_path }}" alt="cart screenshot for {{ c.portal }}">
    </details>
  {% endif %}
{% endfor %}

</body>
</html>"""
)


def print_cli_report(report: ComparisonReport, console: Console | None = None) -> None:
    """Render the comparison as a rich table to the terminal."""
    console = console or Console()

    summary = Table(title="Cart totals", show_lines=False)
    summary.add_column("Portal", style="bold")
    summary.add_column("Subtotal", justify="right")
    summary.add_column("Delivery", justify="right")
    summary.add_column("Handling", justify="right")
    summary.add_column("Discount", justify="right")
    summary.add_column("Grand Total", justify="right", style="bold")
    summary.add_column("Items added", justify="right")
    summary.add_column("Status")

    cheapest = report.cheapest_portal
    for c in report.carts:
        if c.error:
            summary.add_row(
                c.portal, "—", "—", "—", "—", "—",
                f"{c.items_added}/{len(c.items)}",
                f"[red]✗ {c.error[:60]}[/red]",
            )
            continue
        portal_label = f"[green]{c.portal} ★[/green]" if c.portal == cheapest else c.portal
        summary.add_row(
            portal_label,
            f"₹{c.subtotal:,.2f}",
            f"₹{c.delivery_fee:,.2f}",
            f"₹{c.handling_fee:,.2f}",
            f"₹{c.discount:,.2f}",
            f"[green]₹{c.grand_total:,.2f}[/green]" if c.portal == cheapest else f"₹{c.grand_total:,.2f}",
            f"{c.items_added}/{len(c.items)}",
            "ok",
        )
    console.print(summary)

    for c in report.carts:
        if c.error:
            continue
        t = Table(title=f"{c.portal} — items", show_lines=False, expand=True)
        t.add_column("Requested", overflow="fold")
        t.add_column("Matched", overflow="fold")
        t.add_column("Pack")
        t.add_column("Price", justify="right")
        t.add_column("Conf", justify="right")
        t.add_column("Cart")
        for m in c.items:
            conf_str = f"{m.confidence:.2f}"
            if m.confidence < 0.5:
                conf_str = f"[yellow]{conf_str}[/yellow]"
            in_cart = "✅" if m.added_to_cart else f"[red]❌ {m.add_error or ''}[/red]"
            t.add_row(
                m.requested.raw,
                m.title,
                m.pack_size,
                f"₹{m.price:,.2f}",
                conf_str,
                in_cart,
            )
        console.print(t)

    if cheapest:
        console.print(
            f"\n[bold green]Cheapest portal: {cheapest}[/bold green] — "
            f"open it in your browser and complete checkout manually."
        )
    else:
        console.print(
            "\n[red]No portal returned a usable cart. See errors above.[/red]"
        )


def save_html_report(report: ComparisonReport, dest_dir: Path | None = None) -> Path:
    """Render the HTML report and return its path."""
    dest_dir = dest_dir or (config.REPORTS_DIR / datetime.now().strftime("%Y%m%d_%H%M%S"))
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Copy screenshots into the report dir so the HTML is self-contained.
    for c in report.carts:
        if c.screenshot_path and Path(c.screenshot_path).exists():
            src = Path(c.screenshot_path)
            dst = dest_dir / src.name
            try:
                dst.write_bytes(src.read_bytes())
                c.screenshot_path = src.name  # use relative path in HTML
            except Exception:
                pass

    html = HTML_TEMPLATE.render(report=report)
    out = dest_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    return out
