import pytest

from payments.plans import (
    AI_CREDIT_PACKS,
    PLANS,
    PUBLIC_PLANS,
    PlanCode,
    SubscriptionPlan,
    get_plan,
    platform_catalog_view,
)


def test_catalogue_contient_les_trois_offres_publiques_avenqo() -> None:
    assert [plan.code for plan in PLANS] == [
        PlanCode.BASE,
        PlanCode.PROFESSIONAL,
        PlanCode.ENTERPRISE,
    ]


@pytest.mark.parametrize("plan", PLANS)
def test_retail_est_selectionnable_dans_chaque_offre(
    plan: SubscriptionPlan,
) -> None:
    assert plan.allows_module("retail") is True


def test_custom_enterprise_demande_un_contact_commercial() -> None:
    assert get_plan("custom_enterprise").requires_sales_contact is True


def test_catalogue_public_ne_contient_pas_custom_enterprise() -> None:
    assert [plan.code for plan in PLANS] == [
        PlanCode.BASE,
        PlanCode.PROFESSIONAL,
        PlanCode.ENTERPRISE,
    ]


def test_allocations_mensuelles_de_credits_sont_centralisees_par_offre() -> None:
    assert get_plan("demo").monthly_ai_credits == 15_000
    assert get_plan("professional").monthly_ai_credits == 45_000
    assert get_plan("enterprise").monthly_ai_credits == 100_000


def test_official_module_quotas_are_two_and_five() -> None:
    assert get_plan("base").max_selectable_modules == 2
    assert get_plan("demo").max_selectable_modules == 2
    assert get_plan("professional").max_selectable_modules == 5
    assert get_plan("enterprise").max_selectable_modules == 11


def test_tarification_canonique_cad_et_usd_est_definie() -> None:
    base = get_plan("base")
    assert base.monthly_price_cad == 69.99
    assert base.monthly_price_usd is None

    pro = get_plan("professional")
    assert pro.monthly_price_cad == 199.99
    assert pro.monthly_price_usd is None

    enterprise = get_plan("enterprise")
    assert enterprise.monthly_price_cad == 449.99
    assert enterprise.monthly_price_usd is None


def test_offre_inconnue_est_refusee() -> None:
    with pytest.raises(ValueError, match="Offre Avenqo inconnue"):
        get_plan("inconnue")


def test_platform_catalog_locks_prices_and_labels_25000_as_addon() -> None:
    before = [
        (plan.code, plan.monthly_price_cad, plan.monthly_ai_credits)
        for plan in PUBLIC_PLANS
    ]
    catalog = platform_catalog_view()
    assert [
        (plan.code, plan.monthly_price_cad, plan.monthly_ai_credits)
        for plan in PUBLIC_PLANS
    ] == before
    assert catalog["scope"] == "platform_metadata_only"
    assert catalog["currency"] == "CAD"
    assert catalog["read_only"] is True
    assert catalog["business_access"] is False
    assert [plan["code"] for plan in catalog["plans"]] == ["base", "professional", "enterprise"]

    plans = {plan["code"]: plan for plan in catalog["plans"]}
    assert plans["base"]["monthly_price_cad"] == 69.99
    assert plans["base"]["included_monthly_credits"] == 15_000
    assert plans["base"]["max_selectable_modules"] == 2
    assert plans["base"]["max_users"] is None
    assert plans["base"]["max_sites"] == 1
    assert plans["base"]["max_voice_agents"] == 1
    assert plans["base"]["max_concurrent_calls"] == 1
    assert plans["professional"]["monthly_price_cad"] == 199.99
    assert plans["professional"]["included_monthly_credits"] == 45_000
    assert plans["professional"]["max_selectable_modules"] == 5
    assert plans["professional"]["max_users"] is None
    assert plans["professional"]["max_sites"] == 3
    assert plans["professional"]["max_voice_agents"] == 3
    assert plans["professional"]["max_concurrent_calls"] == 2
    assert plans["enterprise"]["monthly_price_cad"] == 449.99
    assert plans["enterprise"]["included_monthly_credits"] == 100_000
    assert plans["enterprise"]["requires_sales_contact"] is False
    assert plans["professional"]["included_monthly_credits"] == 45_000
    assert plans["base"]["included_monthly_credits"] != 45_000

    assert {
        (pack["code"], pack["credits"], pack["price_cad"], pack["kind"], pack["included_in_monthly_plan"])
        for pack in catalog["credit_add_ons"]
    } == {
        (pack.code, pack.credits, pack.price_cad, "add_on", False)
        for pack in AI_CREDIT_PACKS
    }
    add_ons = {pack["code"]: pack for pack in catalog["credit_add_ons"]}
    assert add_ons["credits_25000"]["credits"] == 25_000
    assert add_ons["credits_25000"]["price_cad"] == 69.99
    assert add_ons["credits_25000"]["kind"] == "add_on"
    assert add_ons["credits_25000"]["included_in_monthly_plan"] is False
    assert add_ons["professional_25000"]["credits"] == 25_000
    assert add_ons["professional_25000"]["price_cad"] == 25
    assert add_ons["professional_25000"]["kind"] == "add_on"
    assert add_ons["professional_25000"]["included_in_monthly_plan"] is False
    assert catalog["credit_add_on_aliases"] == [{
        "code": "professional_extra",
        "canonical_code": "credits_25000",
        "kind": "add_on",
        "included_in_monthly_plan": False,
    }]
    assert "usd" not in str(catalog).lower()


@pytest.mark.parametrize("code,monthly,annual,modules,credits,sites", [
    ("base", 69.99, 749.99, 2, 15000, 1),
    ("professional", 199.99, 2149.99, 5, 45000, 3),
    ("enterprise", 449.99, 4799.99, 11, 100000, 10),
])
def test_master_new_accounts_and_grandfathered_catalog(code, monthly, annual, modules, credits, sites):
    from payments.master_catalog import CATALOG_VERSION, PREVIOUS_MASTER_VERSION
    from payments.plans import plan_for_account
    master = plan_for_account(code, CATALOG_VERSION)
    assert (master.monthly_price_cad, master.annual_price_cad, master.max_selectable_modules, master.monthly_ai_credits, master.max_sites) == (monthly, annual, modules, credits, sites)
    assert master.requires_sales_contact is False and master.max_users is None
    prev_master = plan_for_account(code, PREVIOUS_MASTER_VERSION)
    assert prev_master.monthly_ai_credits == {"base": 6500, "professional": 25000, "enterprise": 50000}[code]
    old = plan_for_account(code, "current")
    assert old.monthly_price_cad == {"base": 39.99, "professional": 89.99, "enterprise": 249.99}[code]
    assert old.requires_sales_contact is (code == "enterprise")


def test_generated_master_catalog_is_in_sync():
    from pathlib import Path
    from scripts.generate_master_catalog import generated_files
    root = Path(__file__).resolve().parents[2]
    for relative, content in generated_files():
        assert (root / relative).read_text(encoding="utf-8") == content
