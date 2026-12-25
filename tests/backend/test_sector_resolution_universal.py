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
