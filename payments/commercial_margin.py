"""Documented gross-margin estimates. Not measured invoices."""

from __future__ import annotations

from decimal import Decimal

FX_USD_CAD = Decimal("1.4426")
FX_CAD_USD = (Decimal("1") / FX_USD_CAD).quantize(Decimal("0.000001"))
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
    "base": (None, 15_000, 250, 1),
    "professional": (None, 45_000, 750, 3),
    "enterprise": (None, 100_000, 2_000, 10),
}
MINIMUM_TARGET_MARGIN = Decimal("0.70")
OPTIMAL_TARGET_MARGIN_LOW = Decimal("0.80")
OPTIMAL_TARGET_MARGIN_HIGH = Decimal("0.85")

STORAGE_PROVIDER_RATES_USD_PER_TB: dict[str, Decimal] = {
    "backblaze_b2": Decimal("6.95"),
    "cloudflare_r2": Decimal("18.50"),
    "tigris": Decimal("20.00"),
}

DEFAULT_OTHER_DIRECT_CAD_PER_MONTH: dict[str, Decimal] = {
    "base": Decimal("5.00"),
    "professional": Decimal("15.00"),
    "enterprise": Decimal("30.00"),
}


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


def simulate_2027_offer_matrix(
    *,
    utilization_levels: tuple[Decimal, ...] = (Decimal("0.30"), Decimal("0.60"), Decimal("1.00")),
    storage_providers: tuple[str, ...] = ("backblaze_b2", "cloudflare_r2", "tigris"),
    fx_usd_cad: Decimal = FX_USD_CAD,
    include_cost_shock: bool = True,
) -> list[dict[str, object]]:
    """Simulate all 6 canonical 2027 offers (Base/Pro/Ent x Month/Year).

    Clearly marked scenario_only — not verified vendor invoices.
    """
    from payments.master_catalog import OFFERS, TB

    multipliers = (Decimal("1.00"), Decimal("1.20")) if include_cost_shock else (Decimal("1.00"),)
    rows: list[dict[str, object]] = []
    for provider in storage_providers:
        storage_usd_per_tb = STORAGE_PROVIDER_RATES_USD_PER_TB[provider]
        for offer in OFFERS:
            storage_tb = Decimal(offer.document_storage_bytes) / Decimal(TB)
            other_direct = DEFAULT_OTHER_DIRECT_CAD_PER_MONTH[offer.code]
            for interval in ("month", "year"):
                months = Decimal(12 if interval == "year" else 1)
                price_cad = Decimal(offer.annual_cad_cents if interval == "year" else offer.monthly_cad_cents) / 100
                fee_cad = stripe_fee(price_cad)
                monthly_revenue_equiv = price_cad / months
                for util in utilization_levels:
                    for mult in multipliers:
                        ai_cad = Decimal(offer.monthly_ai_credits) * util * CREDIT_COST_USD * fx_usd_cad * mult
                        storage_cad = storage_tb * util * storage_usd_per_tb * fx_usd_cad * mult
                        direct_monthly_cad = ai_cad + storage_cad + (other_direct * mult)
                        total_cost_cad = direct_monthly_cad * months + fee_cad
                        margin = ((price_cad - total_cost_cad) / price_cad).quantize(Decimal("0.0001"))
                        rows.append({
                            "offer": offer.code,
                            "interval": interval,
                            "storage_provider": provider,
                            "storage_usd_per_tb": float(storage_usd_per_tb),
                            "utilization_pct": int(util * 100),
                            "cost_shock_pct": int((mult - 1) * 100),
                            "monthly_revenue_equiv_cad": float(monthly_revenue_equiv.quantize(Decimal("0.01"))),
                            "monthly_ai_cost_cad": float(ai_cad.quantize(Decimal("0.01"))),
                            "monthly_storage_cost_cad": float(storage_cad.quantize(Decimal("0.01"))),
                            "monthly_other_direct_cad": float((other_direct * mult).quantize(Decimal("0.01"))),
                            "monthly_stripe_fee_equiv_cad": float((fee_cad / months).quantize(Decimal("0.01"))),
                            "monthly_total_cost_cad": float((total_cost_cad / months).quantize(Decimal("0.01"))),
                            "gross_margin": float(margin),
                            "gross_margin_pct": float((margin * 100).quantize(Decimal("0.1"))),
                            "target_70_met": margin >= MINIMUM_TARGET_MARGIN,
                            "optimal_80_met": margin >= OPTIMAL_TARGET_MARGIN_LOW,
                            "other_direct_status": "simulation_assumption_unverified",
                            "evidence_status": "scenario_only",
                        })
    return rows


def simulate_2027_scale_matrix(
    *,
    company_counts: tuple[int, ...] = (10, 50, 100, 500, 1_000),
    utilization_profiles: tuple[tuple[str, Decimal], ...] = (
        ("low", Decimal("0.20")),
        ("medium", Decimal("0.50")),
        ("high", Decimal("0.80")),
        ("maximum", Decimal("1.00")),
    ),
    cost_shocks: tuple[Decimal, ...] = (Decimal("1.00"), Decimal("1.20"), Decimal("1.30")),
    storage_providers: tuple[str, ...] = ("backblaze_b2", "cloudflare_r2", "tigris"),
    plan_mix: dict[str, Decimal] | None = None,
    fx_usd_cad: Decimal = FX_USD_CAD,
    interval: str = "month",
) -> list[dict[str, object]]:
    """Multi-company scale & stress matrix (10..1,000 companies x low/med/high/max x 0/+20/+30%).

    STRICTLY simulation/scenario data — never presented as verified invoices.
    """
    from payments.master_catalog import OFFERS_BY_CODE, TB

    mix = plan_mix or {
        "base": Decimal("0.50"),
        "professional": Decimal("0.40"),
        "enterprise": Decimal("0.10"),
    }
    months = Decimal(12 if interval == "year" else 1)
    rows: list[dict[str, object]] = []
    for provider in storage_providers:
        storage_usd_per_tb = STORAGE_PROVIDER_RATES_USD_PER_TB[provider]
        for n_companies in company_counts:
            for profile_name, util in utilization_profiles:
                for mult in cost_shocks:
                    monthly_rev = Decimal("0")
                    monthly_ai = Decimal("0")
                    monthly_storage = Decimal("0")
                    monthly_other = Decimal("0")
                    monthly_stripe = Decimal("0")
                    for code, share in mix.items():
                        offer = OFFERS_BY_CODE[code]
                        count = Decimal(n_companies) * share
                        price_cad = Decimal(
                            offer.annual_cad_cents if interval == "year" else offer.monthly_cad_cents
                        ) / 100
                        storage_tb = Decimal(offer.document_storage_bytes) / Decimal(TB)
                        other_direct = DEFAULT_OTHER_DIRECT_CAD_PER_MONTH[code]
                        monthly_rev += count * (price_cad / months)
                        monthly_ai += count * Decimal(offer.monthly_ai_credits) * util * CREDIT_COST_USD * fx_usd_cad * mult
                        monthly_storage += count * storage_tb * util * storage_usd_per_tb * fx_usd_cad * mult
                        monthly_other += count * other_direct * mult
                        monthly_stripe += count * (stripe_fee(price_cad) / months)
                    total_cost = monthly_ai + monthly_storage + monthly_other + monthly_stripe
                    gross_margin_cad = monthly_rev - total_cost
                    margin_ratio = (gross_margin_cad / monthly_rev).quantize(Decimal("0.0001")) if monthly_rev > 0 else Decimal("0")
                    rows.append({
                        "companies": n_companies,
                        "interval": interval,
                        "storage_provider": provider,
                        "usage_profile": profile_name,
                        "utilization_pct": int(util * 100),
                        "cost_shock_pct": int((mult - 1) * 100),
                        "fx_usd_cad": float(fx_usd_cad),
                        "monthly_revenue_cad": float(monthly_rev.quantize(Decimal("0.01"))),
                        "monthly_ai_cost_cad": float(monthly_ai.quantize(Decimal("0.01"))),
                        "monthly_storage_cost_cad": float(monthly_storage.quantize(Decimal("0.01"))),
                        "monthly_other_direct_cad": float(monthly_other.quantize(Decimal("0.01"))),
                        "monthly_stripe_fee_cad": float(monthly_stripe.quantize(Decimal("0.01"))),
                        "monthly_total_cost_cad": float(total_cost.quantize(Decimal("0.01"))),
                        "monthly_gross_margin_cad": float(gross_margin_cad.quantize(Decimal("0.01"))),
                        "gross_margin_pct": float((margin_ratio * 100).quantize(Decimal("0.1"))),
                        "target_70_met": margin_ratio >= MINIMUM_TARGET_MARGIN,
                        "optimal_80_met": margin_ratio >= OPTIMAL_TARGET_MARGIN_LOW,
                        "other_direct_status": "simulation_assumption_unverified",
                        "evidence_status": "scenario_only",
                    })
    return rows
