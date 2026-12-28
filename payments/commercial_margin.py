"""Documented gross-margin estimates. Not measured invoices."""

from __future__ import annotations

from decimal import Decimal

FX_USD_CAD = Decimal("1.4426")
CREDIT_COST_USD = Decimal("0.00030")
STRIPE_RATE = Decimal("0.029")
STRIPE_FIXED_CAD = Decimal("0.30")
VOICE_USD_PER_MINUTE = Decimal("0.111")
OBJECT_STORAGE_USD_PER_GIB = Decimal("0.015")


def stripe_fee(price_cad: Decimal) -> Decimal:
    return (price_cad * STRIPE_RATE + STRIPE_FIXED_CAD).quantize(Decimal("0.0001"))


def gross_margin(price_cad: Decimal, direct_cost_cad: Decimal) -> Decimal:
    cost = direct_cost_cad + stripe_fee(price_cad)
    return ((price_cad - cost) / price_cad).quantize(Decimal("0.0001"))


def credit_pack_cost_cad(credits: int, *, provider_multiplier: Decimal = Decimal("1")) -> Decimal:
    return (Decimal(credits) * CREDIT_COST_USD * FX_USD_CAD * provider_multiplier).quantize(Decimal("0.0001"))


def voice_pack_cost_cad(minutes: int) -> Decimal:
    return (Decimal(minutes) * VOICE_USD_PER_MINUTE * FX_USD_CAD).quantize(Decimal("0.0001"))


# Owner-approved targets (2026-12-28), conditional on cost and capacity
# certification. These are deliberately not runtime entitlements or Stripe
# prices. Document storage is separate from the dataset import limits.
CAPACITY_TARGETS = {
    "base": (None, 6_500, 500, 1),
    "professional": (None, 25_000, 2_048, 3),
    "enterprise": (None, 50_000, 3_072, 10),
}
MINIMUM_TARGET_MARGIN = Decimal("0.70")


def capacity_target_margin(
    price_cad: Decimal, monthly_credits: int, document_storage_gib: int, *,
    interval: str = "month", provider_multiplier: Decimal = Decimal("1"),
) -> Decimal:
    """Full usage estimate before hosting, support and additional services.

    Annual Stripe fees are applied once to the annual payment. Neither this
    calculation nor hitting its threshold constitutes an economic certification.
    """
    if interval not in {"month", "year"}:
        raise ValueError("interval must be month or year")
    months = Decimal(12 if interval == "year" else 1)
    monthly_direct = (
        credit_pack_cost_cad(monthly_credits, provider_multiplier=provider_multiplier)
        + Decimal(document_storage_gib) * OBJECT_STORAGE_USD_PER_GIB * FX_USD_CAD * provider_multiplier
    )
    return gross_margin(price_cad, monthly_direct * months)
