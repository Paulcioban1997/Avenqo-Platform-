"""Unit tests for universal sector code alias resolution (Phase 8.1 Lot 1)."""

from __future__ import annotations

import pytest

from shared.company_sectors import COMPANY_SECTORS
from shared.sector_profiles import get_sector_profile, get_sector_template, resolve_sector_profile_id


def test_all_company_sectors_resolve_without_custom_fallback():
    for s in COMPANY_SECTORS:
        if s.code in {"custom", "public_services", "events"}:
            continue
        tpl = get_sector_template(s.code)
        assert tpl["name_fr"] != "Autre secteur d'activité", (
            f"Sector code {s.code!r} (engine={s.engine_sector!r}) erroneously fell back to other_custom"
        )


@pytest.mark.parametrize(
    ("code", "expected_profile_id"),
    [
        ("retail", "retail_ecommerce"),
        ("ecommerce", "retail_ecommerce"),
        ("wholesale", "retail_ecommerce"),
        ("retail_commerce", "retail_ecommerce"),
        ("transport", "transport_logistics"),
        ("delivery_courier", "transport_logistics"),
        ("auto", "garage_auto"),
        ("medical", "health_clinic"),
        ("restaurant", "restaurant_cafe"),
        ("hospitality", "hospitality_tourism"),
        ("beauty", "hair_beauty"),
        ("manufacturing", "manufacturing_distribution"),
        ("pharmacy", "pharmacy"),
        ("construction", "construction"),
        ("real_estate", "real_estate"),
        ("education", "education"),
    ],
)
def test_canonical_aliases_map_to_expected_profiles(code: str, expected_profile_id: str):
    assert resolve_sector_profile_id(code) == expected_profile_id
    profile = get_sector_profile(code)
    assert profile.id == expected_profile_id
    tpl = get_sector_template(code)
    assert tpl["name_fr"] == profile.name_fr


def test_produits_ero_retail_never_falls_back_to_other():
    tpl = get_sector_template("retail")
    assert tpl["name_fr"] == "Commerce & E-commerce"
    assert tpl["name_en"] == "Retail & E-commerce"
    assert "transport" not in tpl["recommended_modules"]

def test_new_custom_engine_sectors_have_distinct_safe_configuration():
    from shared.adaptive_business_engine import get_sector_blueprint
    from shared.company_sectors import company_sector_label

    codes = [s.code for s in COMPANY_SECTORS
             if s.engine_sector == "custom" and s.code not in {"custom", "events", "public_services"}]
    assert len(codes) == 9
    features, kpis, positions = set(), set(), set()
    for code in codes:
        template = get_sector_template(code)
        blueprint = get_sector_blueprint(code)
        assert template["name_fr"] == company_sector_label(code, "fr")
        assert template["availability_status"] == "operational"
        assert not template["automations"]
        assert all(not role["auto_escalate_rbac"] for role in template["roles_hierarchy"])
        assert not any("manage" in p or "approve" in p for p in template["permission_templates"])
        features.add(blueprint.features)
        kpis.add(blueprint.kpis)
        positions.add(blueprint.positions)
    assert len(features) == len(kpis) == len(positions) == len(codes)


@pytest.mark.parametrize('code', [s.code for s in COMPANY_SECTORS])
def test_human_validations_are_complete_rules_not_characters(code: str) -> None:
    from shared.adaptive_business_engine import get_sector_blueprint

    rules = get_sector_blueprint(code).human_validations
    assert isinstance(rules, tuple)
    assert rules and all(isinstance(rule, str) and len(rule) > 3 for rule in rules)
    assert get_sector_template(code)['mandatory_human_validations'] == list(rules)
