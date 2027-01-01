"""Catalogue des offres d'abonnement Avenqo indépendant de Stripe."""

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any

from modules.registry import BUSINESS_MODULE_REGISTRY
from payments.master_catalog import (
    CATALOG_VERSION,
    OFFERS_BY_CODE,
    PREVIOUS_MASTER_2026_12_OFFERS_BY_CODE,
    PREVIOUS_MASTER_VERSION,
)


class PlanCode(StrEnum):
    """Codes stables utilisés par Avenqo et les futurs adaptateurs de paiement."""

    BASE = "base"
    DEMO = "demo"  # Alias rétrocompatible pour migration transparente
    PROFESSIONAL = "professional"
    ENTERPRISE = "enterprise"
    CUSTOM_ENTERPRISE = "custom_enterprise"


@dataclass(frozen=True, slots=True)
class SubscriptionPlan:
    """Décrit une offre sans dépendre d'un fournisseur de paiement."""

    code: PlanCode
    name: str
    selectable_modules: frozenset[str]
    max_selectable_modules: int | None = None
    exact_modules_count: int | None = None
    max_users: int | None = None
    max_sites: int | None = None
    max_voice_agents: int | None = None
    max_concurrent_calls: int | None = None
    requires_sales_contact: bool = False
    monthly_price_usd: float | None = None
    monthly_price_cad: float | None = None
    annual_price_cad: float | None = None
    monthly_ai_credits: int | None = None

    def allows_module(self, module_code: str) -> bool:
        """Indique si le module peut être choisi avec cette offre."""

        return module_code in self.selectable_modules

    def allows_selection(self, module_codes: set[str]) -> bool:
        if not module_codes.issubset(self.selectable_modules):
            return False
        return (
            self.max_selectable_modules is None
            or len(module_codes) <= self.max_selectable_modules
        )


MODULE_NAMES = {module.key: module.display_name for module in BUSINESS_MODULE_REGISTRY}
ALL_MODULES = frozenset(MODULE_NAMES)

# Tarification canonique PMC Solutions AI (société établie au Canada),
# approuvée par Paul le 2026-12-21, CAD avant taxes :
# - Base : 39.99 CAD / mois, 399.99 CAD / année
# - Professional : 89.99 CAD / mois, 899.99 CAD / année
# - Enterprise : à partir de 249.99 CAD / mois, 2499.99 CAD / année, contrat
# Les abonnements déjà liés à Stripe conservent leur barème via price_schedule.
LEGACY_MONTHLY_PRICE_CAD = {"base": 29.99, "demo": 29.99, "professional": 49.99}
# Les équivalents internationaux (USD, EUR, GBP, etc.) sont convertis selon les devises des pays respectifs.
PRE_MASTER_PUBLIC_PLANS: tuple[SubscriptionPlan, ...] = (
    SubscriptionPlan(
        PlanCode.BASE,
        "Base",
        ALL_MODULES,
        max_selectable_modules=2,
        exact_modules_count=2,
        max_users=None,
        max_sites=1,
        max_voice_agents=1,
        max_concurrent_calls=1,
        monthly_price_usd=21.99,
        monthly_price_cad=39.99,
        annual_price_cad=399.99,
        monthly_ai_credits=6_500,
    ),
    SubscriptionPlan(
        PlanCode.PROFESSIONAL,
        "Professional",
        ALL_MODULES,
        max_selectable_modules=5,
        exact_modules_count=5,
        max_users=None,
        max_sites=3,
        max_voice_agents=3,
        max_concurrent_calls=2,
        monthly_price_usd=36.99,
        monthly_price_cad=89.99,
        annual_price_cad=899.99,
        monthly_ai_credits=25_000,
    ),
    SubscriptionPlan(
        PlanCode.ENTERPRISE,
        "Enterprise",
        ALL_MODULES,
        requires_sales_contact=True,
        monthly_price_cad=249.99,
        annual_price_cad=2499.99,
    ),
)

PRE_MASTER_PLANS_BY_CODE = {plan.code: plan for plan in PRE_MASTER_PUBLIC_PLANS}

def _master_plan(previous: SubscriptionPlan) -> SubscriptionPlan:
    offer = OFFERS_BY_CODE[previous.code.value]
    return replace(
        previous,
        max_selectable_modules=offer.modules,
        max_sites=offer.locations,
        monthly_price_cad=offer.monthly_cad_cents / 100,
        monthly_price_usd=None,
        annual_price_cad=offer.annual_cad_cents / 100,
        monthly_ai_credits=offer.monthly_ai_credits,
        requires_sales_contact=False,
    )

PUBLIC_PLANS = tuple(_master_plan(previous) for previous in PRE_MASTER_PUBLIC_PLANS)

INTERNAL_COMPATIBILITY_PLANS: tuple[SubscriptionPlan, ...] = (
    *PUBLIC_PLANS,
    replace(PUBLIC_PLANS[0], code=PlanCode.DEMO),
    SubscriptionPlan(
        PlanCode.CUSTOM_ENTERPRISE,
        "Custom Enterprise",
        ALL_MODULES,
        requires_sales_contact=True,
    ),
)

PLANS = PUBLIC_PLANS
PLANS_BY_CODE = {plan.code: plan for plan in INTERNAL_COMPATIBILITY_PLANS}


def plan_for_account(code: PlanCode | str, price_schedule: str | None) -> SubscriptionPlan:
    """Keep prior Master and pre-Master terms for existing accounts, including negotiated Enterprise."""
    plan = get_plan(code)
    if price_schedule == CATALOG_VERSION:
        return plan
    base_key = PlanCode.BASE if plan.code == PlanCode.DEMO else plan.code
    if price_schedule == PREVIOUS_MASTER_VERSION:
        prev_offer = PREVIOUS_MASTER_2026_12_OFFERS_BY_CODE.get(base_key.value)
        if prev_offer is not None:
            return replace(
                plan,
                max_selectable_modules=prev_offer.modules,
                max_sites=prev_offer.locations,
                monthly_price_cad=prev_offer.monthly_cad_cents / 100,
                monthly_price_usd=None,
                annual_price_cad=prev_offer.annual_cad_cents / 100,
                monthly_ai_credits=prev_offer.monthly_ai_credits,
                requires_sales_contact=False,
            )
    previous = PRE_MASTER_PLANS_BY_CODE.get(base_key)
    return replace(previous, code=plan.code) if previous is not None else plan


def contractual_monthly_cad(code: PlanCode | str, price_schedule: str | None) -> float | None:
    plan = plan_for_account(code, price_schedule)
    if price_schedule == "legacy_2026":
        return LEGACY_MONTHLY_PRICE_CAD.get(plan.code.value, plan.monthly_price_cad)
    return plan.monthly_price_cad



@dataclass(frozen=True, slots=True)
class AICreditPack:
    code: str
    plan_code: PlanCode
    credits: int
    price_usd: int | Decimal
    price_cad: int | Decimal


AI_CREDIT_PACKS: tuple[AICreditPack, ...] = (
    AICreditPack("credits_6500", PlanCode.BASE, credits=6_500, price_usd=19.99, price_cad=19.99),
    AICreditPack("credits_25000", PlanCode.PROFESSIONAL, credits=25_000, price_usd=69.99, price_cad=69.99),
    # 129.99 keeps the documented 70% gate after a +20% provider-cost sensitivity.
    # 109.99 meets 70% only on the base 0.00030 USD hypothesis.
    AICreditPack("credits_65000", PlanCode.PROFESSIONAL, credits=65_000, price_usd=129.99, price_cad=129.99),
    # Historical aliases keep their former amounts so delayed Checkout sessions stay reconcilable.
    AICreditPack("demo_extra", PlanCode.BASE, credits=6_500, price_usd=10, price_cad=10),
    AICreditPack("professional_6500", PlanCode.PROFESSIONAL, credits=6_500, price_usd=10, price_cad=10),
    AICreditPack("professional_25000", PlanCode.PROFESSIONAL, credits=25_000, price_usd=25, price_cad=25),
)
AI_CREDIT_PACKS_BY_CODE = {pack.code: pack for pack in AI_CREDIT_PACKS}
# Preserve delayed Checkout sessions created before the Phase 2 code rename.
AI_CREDIT_PACKS_BY_CODE["professional_extra"] = AI_CREDIT_PACKS_BY_CODE["credits_25000"]


def get_plan(code: PlanCode | str) -> SubscriptionPlan:
    """Retourne l'offre correspondant à son code stable."""

    try:
        return PLANS_BY_CODE[PlanCode(code)]
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Offre Avenqo inconnue : {code}") from exc


def get_ai_credit_pack(code: str) -> AICreditPack:
    try:
        return AI_CREDIT_PACKS_BY_CODE[code]
    except KeyError as exc:
        raise ValueError(f"Pack de crédits Avenqo inconnu : {code}") from exc


# Upload math in this codebase treats "MB" as MiB (1024 * 1024 bytes) and
# "GB" as GiB (1024 ** 3 bytes). Commercial pages say "Mo"; the enforced
# ceiling below is 250 MiB, which is the provisional commercial file limit.
BYTES_PER_MIB = 1024 * 1024
BYTES_PER_GIB = 1024 * BYTES_PER_MIB
COMMERCIAL_MAX_FILE_MIB = 250


# Commercial cumulative targets. They stay inactive until object storage is
# technically and economically validated. 500 GiB, 2 TiB and 100 TiB are not
# commercial offers.
COMMERCIAL_STORAGE_TARGET_GIB = {
    PlanCode.BASE: 10,
    PlanCode.DEMO: 10,
    PlanCode.PROFESSIONAL: 50,
    PlanCode.ENTERPRISE: None,
    PlanCode.CUSTOM_ENTERPRISE: None,
}


@dataclass(frozen=True, slots=True)
class DataImportLimits:
    """Limites CORE d'import de données (indépendantes des modules optionnels).

    `max_file_mb` est la taille maximale d'un fichier individuel, en MiB.
    Elle est distincte du stockage cumulé de l'entreprise et s'applique à
    toutes les offres.
    `max_storage_gb` est la cible commerciale de stockage cumulé, en GiB.
    `None` signifie une capacité Enterprise définie par contrat.
    Cette cible n'est pas activée tant que `storage_commercially_approved`
    est faux. 500 Gio, 2 Tio et 100 Tio ne sont pas des offres.
    `max_datasets` est le nombre maximal de jeux de données.
    """

    max_datasets: int
    max_file_mb: int
    max_storage_gb: int | None
    max_storage_label: str
    max_concurrent_uploads: int = 3
    storage_commercially_approved: bool = False

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * BYTES_PER_MIB

    @property
    def max_storage_bytes(self) -> int | None:
        if self.max_storage_gb is None:
            return None
        return self.max_storage_gb * BYTES_PER_GIB

    @property
    def cumulative_quota_enforced(self) -> bool:
        return bool(self.storage_commercially_approved and self.max_storage_gb is not None)


DATA_IMPORT_LIMITS_BY_PLAN: dict[PlanCode, DataImportLimits] = {
    PlanCode.BASE: DataImportLimits(
        max_datasets=100,
        max_file_mb=COMMERCIAL_MAX_FILE_MIB,
        max_storage_gb=COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.BASE],
        max_storage_label="10 GiB commercial target, not activated",
    ),
    PlanCode.DEMO: DataImportLimits(
        max_datasets=100,
        max_file_mb=COMMERCIAL_MAX_FILE_MIB,
        max_storage_gb=COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.DEMO],
        max_storage_label="10 GiB commercial target, not activated",
    ),
    PlanCode.PROFESSIONAL: DataImportLimits(
        max_datasets=1000,
        max_file_mb=COMMERCIAL_MAX_FILE_MIB,
        max_storage_gb=COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.PROFESSIONAL],
        max_storage_label="50 GiB commercial target, not activated",
    ),
    PlanCode.ENTERPRISE: DataImportLimits(
        max_datasets=10000,
        max_file_mb=COMMERCIAL_MAX_FILE_MIB,
        max_storage_gb=COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.ENTERPRISE],
        max_storage_label="custom by contract, not activated",
    ),
    PlanCode.CUSTOM_ENTERPRISE: DataImportLimits(
        max_datasets=10000,
        max_file_mb=COMMERCIAL_MAX_FILE_MIB,
        max_storage_gb=COMMERCIAL_STORAGE_TARGET_GIB[PlanCode.CUSTOM_ENTERPRISE],
        max_storage_label="custom by contract, not activated",
    ),
}


def data_import_limits_for(code: PlanCode | str) -> DataImportLimits:
    """Retourne les limites d'import pour une offre ; retombe sur Base si inconnue."""

    try:
        norm = PlanCode(str(code).lower())
        return DATA_IMPORT_LIMITS_BY_PLAN.get(norm, DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE])
    except (KeyError, ValueError):
        return DATA_IMPORT_LIMITS_BY_PLAN[PlanCode.BASE]


def _catalog_amount(value: int | Decimal) -> int | float:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def platform_catalog_view() -> dict[str, Any]:
    """Projection en lecture seule du catalogue commercial canonique.

    Les crédits mensuels restent sur l'offre. Chaque pack, y compris les
    codes à 25 000 crédits, est un complément et ne remplace pas l'inclusion.
    """

    from payments.master_catalog import master_catalog_view

    canonical_codes = {pack.code for pack in AI_CREDIT_PACKS}
    canonical_by_identity = {id(pack): pack.code for pack in AI_CREDIT_PACKS}
    return {
        "scope": "platform_metadata_only",
        "currency": "CAD",
        "read_only": True,
        "business_access": False,
        "master_candidate": master_catalog_view(),
        "plans": [
            {
                "code": plan.code.value,
                "name": plan.name,
                "monthly_price_cad": plan.monthly_price_cad,
                "annual_price_cad": plan.annual_price_cad,
                "included_monthly_credits": plan.monthly_ai_credits,
                "max_selectable_modules": plan.max_selectable_modules,
                "max_users": plan.max_users,
                "max_sites": plan.max_sites,
                "max_voice_agents": plan.max_voice_agents,
                "max_concurrent_calls": plan.max_concurrent_calls,
                "requires_sales_contact": plan.requires_sales_contact,
            }
            for plan in PUBLIC_PLANS
        ],
        "credit_add_ons": [
            {
                "code": pack.code,
                "kind": "add_on",
                "credits": pack.credits,
                "price_cad": _catalog_amount(pack.price_cad),
                "plan_code": pack.plan_code.value,
                "included_in_monthly_plan": False,
            }
            for pack in AI_CREDIT_PACKS
        ],
        "credit_add_on_aliases": [
            {
                "code": code,
                "canonical_code": canonical_by_identity[id(pack)],
                "kind": "add_on",
                "included_in_monthly_plan": False,
            }
            for code, pack in AI_CREDIT_PACKS_BY_CODE.items()
            if code not in canonical_codes
        ],
    }
