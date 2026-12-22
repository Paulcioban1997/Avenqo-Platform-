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
