"""Pydantic models shared across the agent.

Naming conventions:
- All monetary values are in **rupees (INR)** as floats. Conversions from
  per-portal native units (e.g. Zepto returns paise) happen at the adapter
  boundary — these models never see raw paise.
- Quantities use the unit the user requested (e.g. `2 L`, `500 g`, `6 pcs`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

PortalName = Literal["instamart", "zepto", "bigbasket"]


class ShoppingItem(BaseModel):
    """One line item from the user's shopping list, normalized by the LLM."""

    raw: str = Field(description="The original snippet from the user's input.")
    name: str = Field(description="Canonical product name, lowercase. e.g. 'milk', 'atta'.")
    quantity: float = Field(gt=0, description="Numeric quantity. e.g. 2, 1, 6.")
    unit: str = Field(description="Unit string. e.g. 'L', 'ml', 'kg', 'g', 'pcs', 'pack'.")
    notes: str | None = Field(
        default=None,
        description="Optional preferences. e.g. 'toned', 'organic', 'amul preferred'.",
    )


class ProductCandidate(BaseModel):
    """A single product card returned by a portal's search."""

    title: str
    brand: str | None = None
    pack_size: str = Field(description="As shown on the card. e.g. '1 L', '500 g', '6 pcs'.")
    price: float = Field(ge=0, description="Selling price in INR.")
    mrp: float | None = Field(default=None, ge=0)
    in_stock: bool = True
    product_id: str | None = Field(
        default=None,
        description="Portal-native product/variant ID, when known.",
    )
    locator: str = Field(
        description="Stable selector (CSS / data-testid / xpath) for the add-to-cart button.",
    )
    image_url: str | None = None

    @property
    def discount_pct(self) -> float | None:
        if self.mrp and self.mrp > 0 and self.price < self.mrp:
            return round(100 * (self.mrp - self.price) / self.mrp, 1)
        return None


class MatchedProduct(ProductCandidate):
    """A ProductCandidate that the LLM picked for a given ShoppingItem."""

    requested: ShoppingItem
    confidence: float = Field(ge=0, le=1, description="LLM confidence, 0–1.")
    reason: str = Field(description="Short LLM explanation of why this candidate was picked.")
    added_to_cart: bool = False
    add_error: str | None = None


class CartSummary(BaseModel):
    """Final per-portal cart breakdown after all items have been added."""

    portal: PortalName
    items: list[MatchedProduct] = Field(default_factory=list)
    subtotal: float = Field(ge=0)
    delivery_fee: float = Field(default=0.0, ge=0)
    handling_fee: float = Field(default=0.0, ge=0)
    taxes: float = Field(default=0.0, ge=0)
    discount: float = Field(default=0.0, ge=0)
    grand_total: float = Field(ge=0)
    eta_minutes: int | None = None
    cart_url: str | None = None
    screenshot_path: str | None = None
    error: str | None = Field(
        default=None,
        description="Set if the portal failed (e.g. blocked, login expired).",
    )

    @property
    def items_added(self) -> int:
        return sum(1 for i in self.items if i.added_to_cart)

    @property
    def items_failed(self) -> int:
        return sum(1 for i in self.items if not i.added_to_cart)


class ComparisonReport(BaseModel):
    """Top-level result handed to the reporter."""

    shopping_list: list[ShoppingItem]
    carts: list[CartSummary]
    generated_at: datetime = Field(default_factory=datetime.now)
    delivery_pincode: str

    @model_validator(mode="after")
    def _check_carts(self) -> "ComparisonReport":
        portals = [c.portal for c in self.carts]
        if len(set(portals)) != len(portals):
            raise ValueError(f"Duplicate portals in carts: {portals}")
        return self

    @property
    def successful_carts(self) -> list[CartSummary]:
        return [c for c in self.carts if c.error is None]

    @property
    def cheapest_portal(self) -> PortalName | None:
        ok = self.successful_carts
        if not ok:
            return None
        return min(ok, key=lambda c: c.grand_total).portal
