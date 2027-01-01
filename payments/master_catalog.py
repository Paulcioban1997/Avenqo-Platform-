"""Owner-approved Master catalog, pending hosted capacity and billing certification.

All new storage limits use decimal SI bytes (GB=10**9, TB=10**12).
These targets do not replace acquired subscription rights or grant entitlements.
The public runtime catalog must not switch until the Master promotion gates pass.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal

CATALOG_VERSION = "master_2027_01"
PREVIOUS_MASTER_VERSION = "master_2026_12_28"
CAPACITY_CERTIFIED = False
TRIAL_DAYS = 7
GB = 10**9
MB = 10**6
TB = 10**12


@dataclass(frozen=True, slots=True)
class MasterOffer:
    code: str
    monthly_cad_cents: int
    annual_cad_cents: int
    modules: int
    monthly_ai_credits: int
    document_storage_bytes: int
    max_document_bytes: int
    logical_database_bytes: int
    max_import_bytes: int
    locations: int
    max_users: None = None
    trial_days: int = TRIAL_DAYS
    self_service: bool = True


# Grandfathered snapshot of the 2026-12-28 Master catalog (preserved for existing accounts).
PREVIOUS_MASTER_2026_12_OFFERS = (
    MasterOffer("base", 6999, 74999, 2, 6500, 100 * GB, 250 * MB, 2 * GB, 100 * MB, 1),
    MasterOffer("professional", 19999, 214999, 5, 25000, 300 * GB, GB, 4 * GB, 250 * MB, 3),
    MasterOffer("enterprise", 44999, 479999, 11, 50000, TB, 2 * GB, 10 * GB, 500 * MB, 10),
)
PREVIOUS_MASTER_2026_12_OFFERS_BY_CODE = {offer.code: offer for offer in PREVIOUS_MASTER_2026_12_OFFERS}

# Canonical AVENQO 2027 target catalog. Remains CAPACITY_CERTIFIED = False until
# real vendor invoices and object storage provider choice (Backblaze B2 vs Tigris)
# are validated by PMC Solutions AI Inc.
OFFERS = (
    MasterOffer("base", 6999, 74999, 2, 15000, 250 * GB, GB, 5 * GB, GB, 1),
    MasterOffer("professional", 19999, 214999, 5, 45000, 750 * GB, 5 * GB, 15 * GB, 2 * GB, 3),
    MasterOffer("enterprise", 44999, 479999, 11, 100000, 2 * TB, 10 * GB, 50 * GB, 5 * GB, 10),
)
OFFERS_BY_CODE = {offer.code: offer for offer in OFFERS}


@dataclass(frozen=True, slots=True)
class EnterpriseStorageExtension:
    code: str
    capacity_bytes: int
    label_fr: str
    label_en: str
    quote_only: bool = True
    purchase_enabled: bool = False


ENTERPRISE_STORAGE_EXTENSIONS = (
    EnterpriseStorageExtension("enterprise_storage_5tb", 5 * TB, "5 To sur devis", "5 TB on quote"),
    EnterpriseStorageExtension("enterprise_storage_10tb", 10 * TB, "10 To sur devis", "10 TB on quote"),
    EnterpriseStorageExtension("enterprise_storage_25tb_plus", 25 * TB, "25 To+ sur devis", "25 TB+ on quote"),
)


@dataclass(frozen=True, slots=True)
class MasterExtension:
    code: str
    unit_amount_cents: int
    interval: str
    capacity: int
    purchase_enabled: bool = False


EXTENSIONS = (
    MasterExtension("ai_10000", 3499, "one_time", 10000),
    MasterExtension("documents_100gb", 1499, "month", 100 * GB),
    MasterExtension("documents_500gb", 4999, "month", 500 * GB),
    MasterExtension("documents_1tb", 7999, "month", TB),
    MasterExtension("database_5gb", 1999, "month", 5 * GB),
    MasterExtension("database_20gb", 6999, "month", 20 * GB),
    MasterExtension("module", 2999, "month", 1),
    MasterExtension("location", 2499, "month", 1),
)
WARNING_PERCENTAGES = (70, 85, 95)
GROWTH_COMPANIES = (10, 100, 500, 1000, 5000, 10000)

# Reference object-storage rates verified 2027-01-01 (kept outside master_catalog_view()).
OBJECT_STORAGE_RATES_USD_PER_TB: dict[str, Decimal] = {
    "backblaze_b2": Decimal("6.95"),
    "cloudflare_r2": Decimal("18.50"),
    "tigris": Decimal("20.00"),
}


def master_catalog_view() -> dict[str, object]:
    """A separate, non-saleable version of the catalog, not an enforcement API."""
    return {
        "version": CATALOG_VERSION,
        "previous_version": PREVIOUS_MASTER_VERSION,
        "currency": "CAD",
        "tax_included": False,
        "approved_by_owner": True,
        "capacity_certified": CAPACITY_CERTIFIED,
        "saleable": False,
        "quota_scope": "company",
        "storage_unit": "decimal_bytes",
        "warning_percentages": list(WARNING_PERCENTAGES),
        "historical_entitlements_unchanged": True,
        "enterprise_5gb_import_requires_load_test": True,
        "offers": [asdict(offer) for offer in OFFERS],
        "proposed_extensions": [asdict(extension) for extension in EXTENSIONS],
        "enterprise_storage_extensions": [asdict(ext) for ext in ENTERPRISE_STORAGE_EXTENSIONS],
        "voice": "separate_explicit_consent",
    }


@dataclass(frozen=True, slots=True)
class MonthlyDirectCosts:
    """Per-company CAD cost input; values must be reconciled to provider usage.

    No omitted category is implicitly set to zero. Shared platform overhead is
    supplied separately and divided by actual paying companies.
    """
    ai: Decimal
    documents: Decimal
    database: Decimal
    backups: Decimal
    hosting: Decimal
    transfers: Decimal
    connectors: Decimal
    emails: Decimal
    support: Decimal
    active_users: Decimal
    voice_included: Decimal

    def total(self) -> Decimal:
        amounts = asdict(self).values()
        if any(not value.is_finite() or value < 0 for value in amounts):
            raise ValueError("Costs must be finite and nonnegative")
        return sum(amounts, Decimal(0))


def margin_for_offer(
    offer: MasterOffer,
    interval: str,
    costs: MonthlyDirectCosts,
    *,
    companies: int,
    platform_monthly_cad: Decimal,
    stripe_rate: Decimal,
    stripe_fixed_cad: Decimal,
    provider_multiplier: Decimal = Decimal("1"),
) -> dict[str, Decimal]:
    """Analyze actual inputs or estimates; the calculation is not certification."""
    if interval not in ("month", "year") or companies <= 0:
        raise ValueError("Expected a billing interval and positive paying company count")
    if (
        not all(v.is_finite() for v in (platform_monthly_cad, stripe_rate, stripe_fixed_cad, provider_multiplier))
        or platform_monthly_cad < 0 or not 0 <= stripe_rate < 1
        or stripe_fixed_cad < 0 or provider_multiplier < 1
    ):
        raise ValueError("Invalid cost assumption")
    months = Decimal(12 if interval == "year" else 1)
    price = Decimal(offer.annual_cad_cents if interval == "year" else offer.monthly_cad_cents) / 100
    fee = price * stripe_rate + stripe_fixed_cad
    direct = (costs.total() + platform_monthly_cad / companies) * months * provider_multiplier
    margin = (price - fee - direct) / price
    return {
        "revenue_cad": price,
        "payment_fee_cad": fee,
        "direct_cost_cad": direct,
        "margin": margin,
        "monthly_cost_budget_at_70_percent": (price * Decimal("0.30") - fee) / months,
        "monthly_cost_budget_at_85_percent": (price * Decimal("0.15") - fee) / months,
    }


def simulate_growth(
    costs_by_offer: dict[str, dict[str, MonthlyDirectCosts]],
    *,
    platform_monthly_cad_by_size: dict[int, Decimal],
    stripe_rate: Decimal,
    stripe_fixed_cad: Decimal,
) -> list[dict[str, object]]:
    """Evaluate every offer in normal, maximum and +20% scenarios.

    Supply every per-company cost category and overhead for every scale.
    These are mathematical scenarios, not certified invoices or load tests.
    """
    if set(costs_by_offer) != set(OFFERS_BY_CODE):
        raise ValueError("All three offers require costs")
    if set(platform_monthly_cad_by_size) != set(GROWTH_COMPANIES):
        raise ValueError("Measured or estimated overhead must be supplied for every size")
    rows: list[dict[str, object]] = []
    for offer in OFFERS:
        inputs = costs_by_offer[offer.code]
        if set(inputs) != {"normal", "maximum"}:
            raise ValueError("Both normal and maximum utilization are required")
        for companies in GROWTH_COMPANIES:
            for interval in ("month", "year"):
                for scenario, costs, multiplier in (
                    ("normal", inputs["normal"], Decimal("1")),
                    ("maximum", inputs["maximum"], Decimal("1")),
                    ("maximum_plus_20_percent", inputs["maximum"], Decimal("1.20")),
                ):
                    result = margin_for_offer(
                        offer, interval, costs, companies=companies,
                        platform_monthly_cad=platform_monthly_cad_by_size[companies],
                        stripe_rate=stripe_rate, stripe_fixed_cad=stripe_fixed_cad,
                        provider_multiplier=multiplier,
                    )
                    rows.append({
                        "offer": offer.code, "interval": interval, "companies": companies,
                        "scenario": scenario, **result,
                        "target_70_met": result["margin"] >= Decimal("0.70"),
                        "target_85_met": result["margin"] >= Decimal("0.85"),
                        "evidence_status": "scenario_only",
                    })
    return rows
